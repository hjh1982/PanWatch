"""每周周报 Agent — 纯数据拼装（不调用 AI）。

周五收盘后汇总本周 A 股指数、账户/持仓表现、操作流水与下周关注事件，
生成固定六段式文本与公开报告页，并通过 Bark 推送（分组「周报」）。
所有数据来自公开行情与本地账户记录，缺失项统一写「暂无数据」。
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import math

from src.modules.automation import weekly_page
from src.modules.automation.base import AgentContext, AnalysisResult, BaseAgent
from src.modules.market import statistics_weekly
from src.modules.portfolio import upcoming_events
from src.modules.portfolio.api import accounts as portfolio_accounts
from src.modules.portfolio.portfolio_benchmark import (
    DEFAULT_BENCHMARK,
    build_attribution,
    build_portfolio_benchmark,
)
from src.modules.research.analysis_history import save_analysis
from src.platform.marketdata.collectors.kline_collector import get_index_klines
from src.platform.marketdata.models import MarketCode
from src.platform.notifications import bark
from src.platform.notifications.channels import resolve_bark_channel
from src.platform.persistence.database import SessionLocal
from src.platform.persistence.models import Account, AccountTransaction
from src.platform.scheduling.trading_calendar import calendar_known, is_trading_day

logger = logging.getLogger(__name__)

INDEXES = (
    ("000001", "上证指数"),
    ("399001", "深证成指"),
    ("399006", "创业板指"),
    ("000688", "科创50"),
    ("000300", "沪深300"),
)


def _today() -> datetime.date:
    return datetime.date.today()


def _now() -> datetime.datetime:
    return datetime.datetime.now()


def _is_cn_trading_day(day: datetime.date) -> bool:
    if calendar_known("CN", day):
        return is_trading_day("CN", day)
    return day.weekday() < 5


def _cn_trading_days(start: datetime.date, end: datetime.date) -> list[datetime.date]:
    days: list[datetime.date] = []
    day = start
    while day <= end:
        if _is_cn_trading_day(day):
            days.append(day)
        day += datetime.timedelta(days=1)
    return days


def _weekly_pct(bars, week_start: datetime.date, target_end: datetime.date) -> tuple[float | None, float | None]:
    """本周首个交易日前一交易日收盘 → 本周最后交易日收盘。"""
    parsed: list[tuple[datetime.date, float]] = []
    for bar in bars or []:
        try:
            day = datetime.date.fromisoformat(str(bar.date)[:10])
            close = float(bar.close)
        except (AttributeError, TypeError, ValueError):
            continue
        parsed.append((day, close))
    parsed.sort(key=lambda item: item[0])
    base = [close for day, close in parsed if day < week_start]
    in_week = [(day, close) for day, close in parsed if week_start <= day <= target_end]
    if not base or not in_week:
        return None, None
    last_day, last_close = in_week[-1]
    if last_day != target_end or base[-1] <= 0:
        return None, None
    return round((last_close / base[-1] - 1) * 100, 2), round(last_close, 2)


def _fetch_market_extras() -> dict:
    """akshare 最新交易日行业涨跌与两市成交额；失败降级为空。"""
    result: dict = {
        "turnover_yi": None,
        "leading_industries": [],
        "lagging_industries": [],
    }
    try:
        import akshare as ak

        spot = ak.stock_zh_a_spot_em()
        if spot is not None and "成交额" in spot:
            result["turnover_yi"] = round(float(spot["成交额"].sum()) / 1e8, 2)
    except Exception:  # noqa: BLE001
        logger.warning("周报获取两市成交额失败", exc_info=True)
    try:
        import akshare as ak

        board = ak.stock_board_industry_spot_em()
        rows: list[dict] = []
        for record in board.to_dict("records"):
            name = str(record.get("板块名称") or "").strip()
            if not name:
                continue
            try:
                pct = float(record.get("涨跌幅"))
                if not math.isfinite(pct):
                    pct = None
            except (TypeError, ValueError):
                pct = None
            rows.append({"name": name, "pct": pct})
        rows.sort(key=lambda item: item["pct"] if item["pct"] is not None else -999.0, reverse=True)
        result["leading_industries"] = rows[:5]
        result["lagging_industries"] = list(reversed(rows[-5:])) if rows else []
    except Exception:  # noqa: BLE001
        logger.warning("周报获取行业板块失败", exc_info=True)
    return result


def _collect_market(trading_days: list[datetime.date]) -> dict:
    week_start = trading_days[0]
    target_end = trading_days[-1]
    indices: list[dict] = []
    for code, name in INDEXES:
        bars = []
        try:
            bars = get_index_klines(code, MarketCode.CN, days=max(15, len(trading_days) + 10))
        except Exception:  # noqa: BLE001
            logger.warning("周报获取指数K线失败 %s", code, exc_info=True)
        pct, close = _weekly_pct(bars, week_start, target_end)
        indices.append({
            "code": code,
            "name": name,
            "weekly_pct": pct,
            "close": close,
        })
    try:
        extras = _fetch_market_extras()
    except Exception:  # noqa: BLE001
        logger.warning("周报获取市场补充数据失败", exc_info=True)
        extras = {}
    return {
        "indices": indices,
        "turnover_yi": extras.get("turnover_yi"),
        "leading_industries": extras.get("leading_industries") or [],
        "lagging_industries": extras.get("lagging_industries") or [],
    }


def _top_holdings(accounts: list[dict]) -> list[dict]:
    agg: dict[tuple[str, str], dict] = {}
    for acc in accounts or []:
        for pos in acc.get("positions") or []:
            symbol = pos.get("symbol")
            if not symbol:
                continue
            key = (str(pos.get("market") or ""), str(symbol))
            quantity = float(pos.get("quantity") or 0)
            cost_price = float(pos.get("cost_price") or 0)
            rate = float(pos.get("exchange_rate") or 1.0)
            cost_cny = cost_price * quantity * rate
            market_value_cny = pos.get("market_value_cny")
            market_value_cny = (
                float(market_value_cny) if market_value_cny is not None else cost_cny
            )
            current_price = pos.get("current_price")
            if key in agg:
                item = agg[key]
                item["quantity"] += quantity
                item["cost_cny"] += cost_cny
                item["market_value_cny"] += market_value_cny
                if current_price is not None:
                    item["current_price"] = current_price
            else:
                agg[key] = {
                    "symbol": str(symbol),
                    "name": pos.get("name") or str(symbol),
                    "quantity": quantity,
                    "cost_cny": cost_cny,
                    "market_value_cny": market_value_cny,
                    "current_price": current_price,
                }
    rows: list[dict] = []
    for item in agg.values():
        quantity = item["quantity"]
        cost_price = item["cost_cny"] / quantity if quantity > 0 else None
        pnl_pct = None
        if item["cost_cny"] > 0 and item["current_price"] is not None:
            pnl_pct = round(
                (item["market_value_cny"] - item["cost_cny"]) / item["cost_cny"] * 100, 2
            )
        rows.append({
            "symbol": item["symbol"],
            "name": item["name"],
            "current_price": item["current_price"],
            "cost_price": round(cost_price, 4) if cost_price is not None else None,
            "pnl_pct": pnl_pct,
            "market_value_cny": round(item["market_value_cny"], 2),
        })
    rows.sort(key=lambda row: row["market_value_cny"], reverse=True)
    return rows[:10]


def _collect_portfolio(days: int) -> dict:
    db = SessionLocal()
    try:
        summary = portfolio_accounts.get_portfolio_summary(
            include_quotes=True, refresh_exchange_rates=False, db=db
        )
        try:
            holdings = portfolio_accounts._gather_holdings(db)
        except Exception:  # noqa: BLE001
            logger.warning("周报汇总持仓失败", exc_info=True)
            holdings = []
        try:
            cash = portfolio_accounts._enabled_available_funds(db)
        except Exception:  # noqa: BLE001
            cash = float((summary.get("total") or {}).get("available_funds") or 0)
        metrics = None
        attribution: list[dict] = []
        if holdings:
            try:
                metrics = build_portfolio_benchmark(
                    holdings, days=days, benchmark_code=DEFAULT_BENCHMARK, cash=cash
                )
            except Exception:  # noqa: BLE001
                logger.warning("周报计算组合基准失败", exc_info=True)
            try:
                attribution = build_attribution(
                    holdings, days=days, benchmark_code=DEFAULT_BENCHMARK, cash=cash
                )
            except Exception:  # noqa: BLE001
                logger.warning("周报计算收益归因失败", exc_info=True)
        accounts = summary.get("accounts") or []
        total = summary.get("total") or {}
        return {
            "portfolio": {
                "has_accounts": bool(accounts),
                "has_holdings": bool(holdings) or any(acc.get("positions") for acc in accounts),
                "total_assets": float(total.get("total_assets") or 0),
                "available_funds": float(total.get("available_funds") or 0),
                "total_market_value": float(total.get("total_market_value") or 0),
                "metrics": metrics,
                "attribution": attribution,
            },
            "holdings_top": _top_holdings(accounts),
        }
    finally:
        db.close()


def _collect_transactions(
    week_start: datetime.date, end_dt: datetime.datetime
) -> dict:
    start_dt = datetime.datetime.combine(week_start, datetime.time.min)
    db = SessionLocal()
    try:
        accounts = db.query(Account).filter(Account.enabled == True).all()  # noqa: E712
        account_names = {acc.id: acc.name for acc in accounts}
        rows: list[dict] = []
        if account_names:
            txns = (
                db.query(AccountTransaction)
                .filter(
                    AccountTransaction.account_id.in_(list(account_names)),
                    AccountTransaction.traded_at >= start_dt,
                    AccountTransaction.traded_at <= end_dt,
                )
                .order_by(AccountTransaction.traded_at.asc(), AccountTransaction.id.asc())
                .all()
            )
            for txn in txns:
                traded_at = txn.traded_at
                stock = txn.stock
                if traded_at is None or stock is None:
                    continue
                rows.append({
                    "account_id": txn.account_id,
                    "stock_id": txn.stock_id,
                    "account": account_names.get(txn.account_id, ""),
                    "traded_at": traded_at.strftime("%Y-%m-%d %H:%M"),
                    "traded_date": traded_at.date().isoformat(),
                    "symbol": stock.symbol,
                    "name": stock.name,
                    "side": txn.side,
                    "side_label": "买入" if txn.side == "buy" else "卖出",
                    "quantity": txn.quantity,
                    "price": float(txn.price or 0),
                    "amount": float(txn.amount or 0),
                    "fee": float(txn.fee or 0),
                    "realized_pnl": txn.realized_pnl,
                    "note": txn.note or "",
                    "t_trade": False,
                })
        groups: dict[tuple[int, int, str], set[str]] = {}
        for row in rows:
            key = (row["account_id"], row["stock_id"], row["traded_date"])
            groups.setdefault(key, set()).add(row["side"])
        t_groups = {
            key for key, sides in groups.items() if "buy" in sides and "sell" in sides
        }
        for row in rows:
            row["t_trade"] = (
                row["account_id"], row["stock_id"], row["traded_date"]
            ) in t_groups
        summary = {
            "buy_amount": round(sum(r["amount"] for r in rows if r["side"] == "buy"), 2),
            "sell_amount": round(sum(r["amount"] for r in rows if r["side"] == "sell"), 2),
            "realized_pnl": round(
                sum(
                    float(r["realized_pnl"])
                    for r in rows
                    if r["realized_pnl"] is not None
                ),
                2,
            ),
            "fee": round(sum(r["fee"] for r in rows), 2),
            "t_trade_groups": len(t_groups),
        }
        return {"transactions": rows, "transaction_summary": summary}
    finally:
        db.close()


def _collect_statistics(week_start: datetime.date, week_end: datetime.date) -> dict:
    """统计数据周度回顾（煤炭/电解铝/水电/生猪/资金/运价），失败降级为空。"""
    db = SessionLocal()
    try:
        return statistics_weekly.collect(db, week_start, week_end)
    except Exception:  # noqa: BLE001
        logger.warning("周报汇总统计数据失败", exc_info=True)
        return {}
    finally:
        db.close()


async def _collect_statistics_with_timeout(
    week_start: datetime.date, week_end: datetime.date, timeout: float = 120.0
) -> dict:
    """统计数据取数涉及多个外部源，超时或异常都降级为空，不拖住整份周报。"""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_collect_statistics, week_start, week_end),
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001
        logger.warning("周报统计数据采集失败或超时", exc_info=True)
        return {}


def _collect_next_week(
    next_start: datetime.date, next_end: datetime.date
) -> dict:
    days = _cn_trading_days(next_start, next_end)
    events: list[dict] = []
    try:
        db = SessionLocal()
        try:
            all_events = upcoming_events.collect_portfolio_events(db, today=_today())
        finally:
            db.close()
        lo, hi = next_start.isoformat(), next_end.isoformat()
        events = sorted(
            [
                ev for ev in all_events
                if lo <= str(ev.get("date") or "") <= hi
            ],
            key=lambda ev: (ev.get("date") or "", ev.get("type") or "", ev.get("symbol") or ""),
        )
    except Exception:  # noqa: BLE001
        logger.warning("周报获取下周事件失败", exc_info=True)
    return {
        "next_week_trading_days": [day.isoformat() for day in days],
        "next_week_events": events,
    }


class WeeklyReportAgent(BaseAgent):
    """每周周报 Agent（纯数据拼装，不调用 AI，Bark 直连推送）"""

    name = "weekly_report"
    display_name = "每周周报"
    description = (
        "周五收盘后程序自动拼装本周市场、账户表现、操作回顾与下周关注，"
        "生成固定六段式周报（含统计数据周度回顾）并推送 Bark（不使用 AI）"
    )
    uses_ai = False

    async def collect(self, context: AgentContext) -> dict:
        today = _today()
        now = _now()
        week_start = today - datetime.timedelta(days=today.weekday())
        trading_days = _cn_trading_days(week_start, today)
        if not trading_days:
            return {
                "skipped": True,
                "reason": "本周无 A 股交易日，周报跳过。",
                "week_start": week_start.isoformat(),
                "week_end": today.isoformat(),
            }
        next_start = week_start + datetime.timedelta(days=7)
        next_end = next_start + datetime.timedelta(days=6)
        (
            market,
            portfolio_data,
            transaction_data,
            statistics,
            next_week,
        ) = await asyncio.gather(
            asyncio.to_thread(_collect_market, trading_days),
            asyncio.to_thread(_collect_portfolio, len(trading_days) + 1),
            asyncio.to_thread(_collect_transactions, week_start, now),
            _collect_statistics_with_timeout(week_start, trading_days[-1]),
            asyncio.to_thread(_collect_next_week, next_start, next_end),
        )
        return {
            "week_start": week_start.isoformat(),
            "week_end": trading_days[-1].isoformat(),
            "as_of": trading_days[-1].isoformat(),
            "generated_at": now.isoformat(timespec="seconds"),
            "trading_days": [day.isoformat() for day in trading_days],
            "days_window": len(trading_days) + 1,
            **market,
            **portfolio_data,
            **transaction_data,
            "statistics": statistics,
            **next_week,
        }

    async def analyze(self, context: AgentContext, data: dict) -> AnalysisResult:
        if data.get("skipped"):
            today = _today()
            return AnalysisResult(
                agent_name=self.name,
                title=f"【{self.display_name}】{today.month}月{today.day}日",
                content=data.get("reason") or "本周无 A 股交易日，周报跳过。",
                raw_data={"skipped": True, "reason": data.get("reason", "")},
            )
        title = weekly_page.weekly_title(data)
        content = weekly_page.render_weekly_text(data)
        subtitle = weekly_page.market_summary(data)
        raw_data = {**data, "subtitle": subtitle}
        result = AnalysisResult(
            agent_name=self.name,
            title=title,
            content=content,
            raw_data=raw_data,
        )
        await asyncio.to_thread(
            save_analysis,
            agent_name=self.name,
            stock_symbol="*",
            content=content,
            title=title,
            raw_data=raw_data,
        )
        return result

    async def should_notify(self, result: AnalysisResult) -> bool:
        return not result.raw_data.get("skipped")

    async def send_notification(self, context: AgentContext, result: AnalysisResult) -> dict:
        channel = await asyncio.to_thread(resolve_bark_channel, self.name)
        if channel is None:
            return {"success": False, "skipped": "no_bark_channel"}
        page_url = ""
        body = result.notify_content or result.content
        if not result.raw_data.get("skipped"):
            page_data = {
                **result.raw_data,
                "title": result.title,
                "content": body,
                "subtitle": result.raw_data.get("subtitle", ""),
            }
            page_url = await asyncio.to_thread(weekly_page.create_weekly_page, page_data)
            if not page_url:
                logger.warning("未配置 panwatch_base_url，周报以纯文本推送")
            else:
                result.raw_data["report_url"] = page_url
        config = channel.config or {}
        extra = {"url": page_url} if page_url else {}
        return await bark.send(
            config.get("device_key", ""),
            result.title,
            "查看报告：%s" % page_url if page_url else body,
            server=(config.get("server_url") or "").strip() or bark.DEFAULT_SERVER,
            subtitle=result.raw_data.get("subtitle", ""),
            group="周报",
            **extra,
        )
