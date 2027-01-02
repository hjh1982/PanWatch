"""每周周报 Agent — 纯数据拼装（不调用 AI）。

周五收盘后汇总本周 A 股指数、账户/持仓表现、操作流水与下周关注事件，
生成固定六段式文本与公开报告页，并通过 Bark 推送（分组「周报」）。
所有数据来自公开行情与本地账户记录，缺失项统一写「暂无数据」。
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
from types import SimpleNamespace
from zoneinfo import ZoneInfo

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
from src.platform.marketdata.collectors.market_http import market_get
from src.platform.marketdata.models import MarketCode
from src.platform.notifications import bark
from src.platform.notifications.channels import resolve_bark_channel
from src.platform.persistence.database import SessionLocal
from src.platform.persistence.models import Account, AccountTransaction
from src.platform.scheduling.trading_calendar import calendar_known, is_trading_day

logger = logging.getLogger(__name__)

_CN_TZ = ZoneInfo("Asia/Shanghai")
_UTC = datetime.timezone.utc

INDEXES = (
    ("000001", "上证指数"),
    ("399001", "深证成指"),
    ("399006", "创业板指"),
    ("000688", "科创50"),
    ("000300", "沪深300"),
)

# 中证一级行业指数（腾讯日K，周涨跌幅口径），替代受东财 push2 限流的日涨跌板块
CSI_INDUSTRIES = (
    ("000928", "能源"),
    ("000929", "材料"),
    ("000930", "工业"),
    ("000931", "可选消费"),
    ("000932", "主要消费"),
    ("000933", "医药卫生"),
    ("000934", "金融地产"),
    ("000935", "信息技术"),
    ("000936", "通信服务"),
    ("000937", "公用事业"),
)

CURRENCY_BY_MARKET = {"HK": "HKD", "US": "USD"}


def _today() -> datetime.date:
    return datetime.datetime.now(_CN_TZ).date()


def _now() -> datetime.datetime:
    """北京时间 naive 时间（容器 TZ 非上海时也准确）。"""
    return datetime.datetime.now(_CN_TZ).replace(tzinfo=None)


def _to_cn_naive(value: datetime.datetime) -> datetime.datetime:
    """数据库 traded_at 存 naive UTC（带时区则按其偏移），统一转北京时间 naive。"""
    if value.tzinfo is not None:
        return value.astimezone(_CN_TZ).replace(tzinfo=None)
    return value.replace(tzinfo=_UTC).astimezone(_CN_TZ).replace(tzinfo=None)


def _cn_to_utc_naive(value: datetime.datetime) -> datetime.datetime:
    return value.replace(tzinfo=_CN_TZ).astimezone(_UTC).replace(tzinfo=None)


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


def _tencent_amount_yi(line: str, prefix: str) -> tuple[float | None, str]:
    """从腾讯 qt 行情行提取成交额（亿元）与行情日期 YYYY-MM-DD。"""
    if not line.startswith(prefix) or '="' not in line:
        return None, ""
    fields = line.split('="', 1)[1].rsplit('"', 1)[0].split("~")
    if len(fields) <= 37 or len(fields[30]) < 8:
        return None, ""
    try:
        amount = float(fields[37]) / 1e4  # 字段单位万元
    except ValueError:
        return None, ""
    stamp = fields[30][:8]
    return amount, f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"


def _fetch_turnover(target_end: datetime.date) -> tuple[float | None, str]:
    """两市成交额（上证指数 + 深证综指口径）：优先腾讯收盘行情，日期须等于本周最后交易日。"""
    text = market_get(
        "https://qt.gtimg.cn/q=sh000001,sz399106",
        host_key="qt.gtimg.cn",
        encoding="gbk",
        trust_env=False,
        min_interval_s=0.2,
        timeout=8.0,
        retries=1,
        raise_for_status=True,
    )
    sh_amount = sz_amount = None
    sh_day = sz_day = ""
    if text:
        for line in text.splitlines():
            if line.startswith("v_sh000001="):
                sh_amount, sh_day = _tencent_amount_yi(line.strip(), "v_sh000001")
            elif line.startswith("v_sz399106="):
                sz_amount, sz_day = _tencent_amount_yi(line.strip(), "v_sz399106")
    if sh_amount is not None and sz_amount is not None and sh_day == target_end.isoformat() == sz_day:
        return round(sh_amount + sz_amount, 2), target_end.isoformat()

    # 新浪备用无行情日期，仅在本周最后交易日距今天不超过 5 天时兜底，并标注实际取数日期
    today = _today()
    if 0 <= (today - target_end).days <= 5:
        sina = market_get(
            "https://hq.sinajs.cn/list=s_sh000001,s_sz399106",
            host_key="hq.sinajs.cn",
            headers={"Referer": "https://finance.sina.com.cn"},
            encoding="gbk",
            trust_env=False,
            timeout=8.0,
            retries=1,
            raise_for_status=True,
        )
        if sina:
            amounts: list[float] = []
            for line in sina.splitlines():
                if '="' not in line:
                    continue
                fields = line.split('="', 1)[1].rsplit('"', 1)[0].split(",")
                if len(fields) > 5:
                    try:
                        amounts.append(float(fields[5]) / 1e4)
                    except ValueError:
                        amounts = []
                        break
            if len(amounts) == 2:
                return round(sum(amounts), 2), today.isoformat()
    return None, ""


def _fetch_csi_industries(week_start: datetime.date, target_end: datetime.date) -> list[dict]:
    rows: list[dict] = []
    for code, name in CSI_INDUSTRIES:
        tsym = f"sh{code}"
        text = market_get(
            "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
            host_key="web.ifzq.gtimg.cn",
            params={"param": f"{tsym},day,,,20,qfq", "_var": "kline_dayqfq"},
            trust_env=False,
            min_interval_s=0.15,
            timeout=8.0,
            retries=1,
            raise_for_status=True,
        )
        if not text or "{" not in text:
            continue
        try:
            payload = json.loads(text[text.index("{"):text.rindex("}") + 1])
            day_rows = (payload.get("data") or {}).get(tsym, {}).get("day") or []
            bars = [
                SimpleNamespace(date=item[0], close=item[2])
                for item in day_rows
                if isinstance(item, (list, tuple)) and len(item) >= 3
            ]
        except (ValueError, TypeError, KeyError):  # noqa: BLE001
            continue
        pct, _ = _weekly_pct(bars, week_start, target_end)
        if pct is not None:
            rows.append({"name": name, "pct": pct, "code": code})
    return rows


def _fetch_market_extras(week_start: datetime.date, target_end: datetime.date) -> dict:
    """两市成交额（腾讯/新浪）与中证一级行业周涨跌（腾讯日K）；失败降级为空。"""
    turnover_yi, turnover_as_of = _fetch_turnover(target_end)
    industry_rows = _fetch_csi_industries(week_start, target_end)
    ranked = sorted(industry_rows, key=lambda item: item["pct"], reverse=True)
    leading = ranked[:5]
    lagging = [row for row in reversed(ranked) if row["pct"] < 0][:5]
    return {
        "turnover_yi": turnover_yi,
        "turnover_as_of": turnover_as_of,
        "leading_industries": leading,
        "lagging_industries": lagging,
        "industry_basis": "中证一级行业周涨跌" if industry_rows else "",
        "industry_count": len(industry_rows),
    }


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
        extras = _fetch_market_extras(week_start, target_end)
    except Exception:  # noqa: BLE001
        logger.warning("周报获取市场补充数据失败", exc_info=True)
        extras = {}
    return {
        "indices": indices,
        "turnover_yi": extras.get("turnover_yi"),
        "turnover_as_of": extras.get("turnover_as_of") or "",
        "leading_industries": extras.get("leading_industries") or [],
        "lagging_industries": extras.get("lagging_industries") or [],
        "industry_basis": extras.get("industry_basis") or "",
        "industry_count": extras.get("industry_count") or 0,
    }


def _top_holdings(accounts: list[dict]) -> list[dict]:
    """按市值前 10 的持仓概览；现价与摊薄成本统一用原币（港币股不再混人民币成本）。"""
    agg: dict[tuple[str, str], dict] = {}
    for acc in accounts or []:
        for pos in acc.get("positions") or []:
            symbol = pos.get("symbol")
            if not symbol:
                continue
            market = str(pos.get("market") or "CN")
            key = (market, str(symbol))
            quantity = float(pos.get("quantity") or 0)
            native_cost = float(pos.get("cost_price") or 0)
            rate = float(pos.get("exchange_rate") or 1.0)
            cost_cny = native_cost * quantity * rate
            cost_native_total = native_cost * quantity
            mv_cny_raw = pos.get("market_value_cny")
            market_value_cny = float(mv_cny_raw) if mv_cny_raw is not None else cost_cny
            current_price = pos.get("current_price")
            if key in agg:
                item = agg[key]
                item["quantity"] += quantity
                item["cost_cny"] += cost_cny
                item["cost_native_total"] += cost_native_total
                item["market_value_cny"] += market_value_cny
                if mv_cny_raw is not None:
                    item["has_quote"] = True
                if current_price is not None:
                    item["current_price"] = float(current_price)
            else:
                agg[key] = {
                    "symbol": str(symbol),
                    "name": pos.get("name") or str(symbol),
                    "market": market,
                    "currency": CURRENCY_BY_MARKET.get(market, "CNY"),
                    "quantity": quantity,
                    "cost_cny": cost_cny,
                    "cost_native_total": cost_native_total,
                    "market_value_cny": market_value_cny,
                    "has_quote": mv_cny_raw is not None and current_price is not None,
                    "current_price": float(current_price) if current_price is not None else None,
                }
    rows: list[dict] = []
    for item in agg.values():
        quantity = item["quantity"]
        cost_price = item["cost_native_total"] / quantity if quantity > 0 else None
        pnl_pct = None
        pnl_amount_cny = None
        if item["has_quote"]:
            pnl_amount_cny = round(item["market_value_cny"] - item["cost_cny"], 2)
            if item["cost_cny"] > 0:
                pnl_pct = round(pnl_amount_cny / item["cost_cny"] * 100, 2)
        rows.append({
            "symbol": item["symbol"],
            "name": item["name"],
            "market": item["market"],
            "currency": item["currency"],
            "current_price": item["current_price"],
            "cost_price": round(cost_price, 4) if cost_price is not None else None,
            "pnl_pct": pnl_pct,
            "pnl_amount_cny": pnl_amount_cny,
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
                if metrics:
                    # 超额与页面展示的两位小数收益保持一致（避免 2.17-2.13 显示 +0.05）
                    p_ret = metrics.get("portfolio_return")
                    b_ret = metrics.get("benchmark_return")
                    if p_ret is not None and b_ret is not None:
                        metrics["excess_return"] = round(float(p_ret) - float(b_ret), 2)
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
        position_quotes: dict[str, dict] = {}
        for acc in accounts:
            for pos in acc.get("positions") or []:
                market = str(pos.get("market") or "CN")
                symbol = str(pos.get("symbol") or "")
                if not symbol:
                    continue
                position_quotes[f"{market}:{symbol}"] = {
                    "symbol": symbol,
                    "name": pos.get("name") or symbol,
                    "market": market,
                    "currency": CURRENCY_BY_MARKET.get(market, "CNY"),
                    "current_price": pos.get("current_price"),
                    "quantity": pos.get("quantity"),
                }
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
            "position_quotes": position_quotes,
        }
    finally:
        db.close()


def _summarize_by_symbol(rows: list[dict]) -> list[dict]:
    agg: dict[tuple[str, str, str], dict] = {}
    for row in rows:
        market = str(row.get("market") or "CN")
        key = (market, str(row.get("symbol") or ""), str(row.get("currency") or "CNY"))
        item = agg.get(key)
        if item is None:
            item = {
                "symbol": str(row.get("symbol") or ""),
                "name": str(row.get("name") or ""),
                "market": market,
                "currency": str(row.get("currency") or "CNY"),
                "buy_qty": 0.0,
                "buy_amount": 0.0,
                "sell_qty": 0.0,
                "sell_amount": 0.0,
            }
            agg[key] = item
        if row.get("side") == "buy":
            item["buy_qty"] += float(row.get("quantity") or 0)
            item["buy_amount"] += float(row.get("amount") or 0)
        else:
            item["sell_qty"] += float(row.get("quantity") or 0)
            item["sell_amount"] += float(row.get("amount") or 0)
    out: list[dict] = []
    for item in agg.values():
        buy_qty, sell_qty = item["buy_qty"], item["sell_qty"]
        buy_amount = round(item["buy_amount"], 2)
        sell_amount = round(item["sell_amount"], 2)
        out.append({
            "symbol": item["symbol"],
            "name": item["name"],
            "market": item["market"],
            "currency": item["currency"],
            "buy_qty": buy_qty,
            "buy_amount": buy_amount,
            "buy_avg": round(buy_amount / buy_qty, 4) if buy_qty > 0 else None,
            "sell_qty": sell_qty,
            "sell_amount": sell_amount,
            "sell_avg": round(sell_amount / sell_qty, 4) if sell_qty > 0 else None,
            "net_qty": buy_qty - sell_qty,
            "net_cash": round(sell_amount - buy_amount, 2),
            "both_sides": buy_qty > 0 and sell_qty > 0,
        })
    out.sort(key=lambda item: abs(item["net_cash"]), reverse=True)
    return out


def _collect_transactions(
    week_start: datetime.date, end_dt: datetime.datetime
) -> dict:
    """汇总本周买卖流水；数据库 traded_at 为 UTC，展示与按日分组统一转北京时间。"""
    start_cn = datetime.datetime.combine(week_start, datetime.time.min)
    end_cn = _to_cn_naive(end_dt) if end_dt.tzinfo is not None else end_dt
    start_utc = _cn_to_utc_naive(start_cn)
    end_utc = _cn_to_utc_naive(end_cn)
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
                    AccountTransaction.traded_at >= start_utc,
                    AccountTransaction.traded_at <= end_utc,
                )
                .order_by(AccountTransaction.traded_at.asc(), AccountTransaction.id.asc())
                .all()
            )
            for txn in txns:
                traded_at = txn.traded_at
                stock = txn.stock
                if traded_at is None or stock is None:
                    continue
                traded_cn = _to_cn_naive(traded_at)
                if not (start_cn <= traded_cn <= end_cn):
                    continue
                market = str(stock.market or "CN")
                rows.append({
                    "account_id": txn.account_id,
                    "stock_id": txn.stock_id,
                    "account": account_names.get(txn.account_id, ""),
                    "traded_at": traded_cn.strftime("%Y-%m-%d %H:%M"),
                    "traded_date": traded_cn.date().isoformat(),
                    "symbol": stock.symbol,
                    "name": stock.name,
                    "market": market,
                    "currency": CURRENCY_BY_MARKET.get(market, "CNY"),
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
        currencies = sorted({r["currency"] for r in rows})
        mixed = len(currencies) > 1
        main_ccy = "CNY" if (mixed or "CNY" in currencies or not currencies) else currencies[0]
        main_rows = [r for r in rows if r["currency"] == main_ccy] if mixed else rows
        buy_amount = round(sum(r["amount"] for r in main_rows if r["side"] == "buy"), 2)
        sell_amount = round(sum(r["amount"] for r in main_rows if r["side"] == "sell"), 2)
        summary = {
            "buy_amount": buy_amount,
            "sell_amount": sell_amount,
            "net_cash_flow": round(sell_amount - buy_amount, 2),
            "realized_pnl": round(
                sum(
                    float(r["realized_pnl"])
                    for r in main_rows
                    if r["realized_pnl"] is not None
                ),
                2,
            ),
            "fee": round(sum(r["fee"] for r in main_rows), 2),
            "t_trade_groups": len(t_groups),
            "currency": main_ccy,
            "mixed_currency": mixed,
        }
        return {
            "transactions": rows,
            "transaction_summary": summary,
            "transactions_by_symbol": _summarize_by_symbol(rows),
        }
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
    events_error = False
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
        events_error = True
        logger.warning("周报获取下周事件失败", exc_info=True)
    return {
        "next_week_trading_days": [day.isoformat() for day in days],
        "next_week_events": events,
        "next_week_events_error": events_error,
    }


def _build_traded_watch(
    by_symbol: list[dict], position_quotes: dict[str, dict]
) -> list[dict]:
    watch: list[dict] = []
    for item in by_symbol or []:
        key = f"{item.get('market') or 'CN'}:{item.get('symbol')}"
        quote = (position_quotes or {}).get(key) or {}
        merged = dict(item)
        merged["current_price"] = quote.get("current_price")
        merged["holding_quantity"] = quote.get("quantity")
        watch.append(merged)
    return watch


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
        position_quotes = portfolio_data.pop("position_quotes", {}) or {}
        by_symbol = transaction_data.get("transactions_by_symbol") or []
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
            "traded_watch": _build_traded_watch(by_symbol, position_quotes),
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
        push_body = (
            weekly_page.push_summary(result.raw_data, result.title)
            if page_url
            else body
        )
        return await bark.send(
            config.get("device_key", ""),
            result.title,
            push_body,
            server=(config.get("server_url") or "").strip() or bark.DEFAULT_SERVER,
            subtitle=result.raw_data.get("subtitle", ""),
            group="周报",
            **extra,
        )
