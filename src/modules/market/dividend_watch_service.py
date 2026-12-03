"""个股股息率监控：按自选列表计算股息率、实际分红比例，并维护承诺分红比例。

数据口径：
- 股息率 = 近 12 个月已实施现金分红（税前，按除息日落入窗口）/ 最新收盘价。
- 实际分红比例 = 最近一个已披露年报年度的现金分红合计 / 该年度基本每股收益。
  同一年度的中期、年度分红按报告期归属同一财年，一并计入。
- 承诺分红比例来自公司股东回报规划，无公开接口，由用户在表格中手动维护。

行情取自腾讯财经公开接口，分红明细取自东方财富；列表首次读取时按持仓 A 股初始化，之后可自行增删。
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.modules.market.statistics_store import StatisticsStore
from src.platform.marketdata.collectors.market_http import market_get
from src.platform.persistence.models import AppSettings, DividendWatchItem, Position, Stock

logger = logging.getLogger(__name__)

DIVIDEND_WATCH_GROUP_ID = "dividendWatch"

_CN_TZ = ZoneInfo("Asia/Shanghai")
_CACHE_TTL_S = 6 * 3600
_TTM_DAYS = 365
_SEED_MARKER_KEY = "dividend_watch_seeded"
_ETF_PREFIXES = ("15", "16", "50", "51", "52", "56", "58")

_QUOTE_URL = "https://qt.gtimg.cn/q="
_QUOTE_HEADERS = {"Referer": "https://gu.qq.com/"}
_BONUS_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_BONUS_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://data.eastmoney.com/",
}
_BONUS_COLUMNS = (
    "SECURITY_CODE,SECURITY_NAME_ABBR,PRETAX_BONUS_RMB,REPORT_DATE,"
    "EX_DIVIDEND_DATE,ASSIGN_PROGRESS,BASIC_EPS"
)

_store = StatisticsStore(
    namespace=DIVIDEND_WATCH_GROUP_ID, default_ttl_sec=_CACHE_TTL_S
)
_lock = threading.Lock()


class DividendWatchError(ValueError):
    """可返回给前端的校验错误。"""


class DividendWatchNotFound(DividendWatchError):
    pass


class DividendWatchExists(DividendWatchError):
    pass


def _now_cn() -> datetime:
    return datetime.now(_CN_TZ)


def _float(value: Any) -> float | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_day(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if len(text) != 10:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def is_watchable_symbol(symbol: str) -> bool:
    code = str(symbol or "").strip()
    if len(code) != 6 or not code.isdigit():
        return False
    return not code.startswith(_ETF_PREFIXES)


def _market_prefix(symbol: str) -> str:
    if symbol.startswith("6"):
        return "sh"
    if symbol.startswith(("4", "8")):
        return "bj"
    return "sz"


def _cache_key(symbols: list[str]) -> str:
    digest = hashlib.sha1(",".join(sorted(symbols)).encode("utf-8")).hexdigest()
    return f"metrics:{digest}"


def _implemented(row: dict) -> bool:
    return "实施" in str(row.get("ASSIGN_PROGRESS") or "")


def compute_metrics(
    symbol: str, price: float | None, rows: list[dict], today: date
) -> dict[str, Any]:
    """单只股票的股息率与实际分红比例（纯计算，便于测试）。"""
    window_start = today - timedelta(days=_TTM_DAYS)
    ttm_dps = 0.0
    has_ttm = False
    by_year: dict[int, float] = {}
    annual_eps: dict[int, float] = {}

    for row in rows:
        if not isinstance(row, dict) or not _implemented(row):
            continue
        per_ten = _float(row.get("PRETAX_BONUS_RMB"))
        if per_ten is None or per_ten <= 0:
            continue
        dps = per_ten / 10
        report_day = _parse_day(row.get("REPORT_DATE"))
        ex_day = _parse_day(row.get("EX_DIVIDEND_DATE"))
        if ex_day is not None:
            if window_start <= ex_day <= today:
                ttm_dps += dps
                has_ttm = True
        if report_day is not None:
            year = report_day.year
            by_year[year] = by_year.get(year, 0.0) + dps
            if report_day.month == 12 and report_day.day == 31:
                eps = _float(row.get("BASIC_EPS"))
                if eps is not None and eps > 0:
                    annual_eps[year] = eps

    yield_pct = (
        round(ttm_dps / price * 100, 2)
        if has_ttm and price is not None and price > 0
        else None
    )

    payout_ratio = None
    payout_year = None
    for year in sorted(annual_eps, reverse=True):
        total = by_year.get(year, 0.0)
        if total > 0:
            payout_ratio = round(total / annual_eps[year] * 100, 2)
            payout_year = year
            break

    return {
        "symbol": symbol,
        "price": price,
        "dividend_per_share_ttm": round(ttm_dps, 4) if has_ttm else None,
        "dividend_yield": yield_pct,
        "payout_ratio": payout_ratio,
        "payout_year": payout_year,
    }


def _fetch_prices(symbols: list[str]) -> dict[str, dict[str, Any]]:
    if not symbols:
        return {}
    query = ",".join(f"{_market_prefix(symbol)}{symbol}" for symbol in symbols)
    text = market_get(
        f"{_QUOTE_URL}{query}",
        host_key="qt.gtimg.cn",
        headers=_QUOTE_HEADERS,
        parse="text",
        encoding="gbk",
        timeout=10.0,
        total_timeout=20.0,
        force_ipv4=True,
        log_label="腾讯个股股息率行情",
    )
    if not isinstance(text, str):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for part in text.split(";"):
        head, _, value = part.strip().partition("=")
        if not head.startswith("v_"):
            continue
        fields = value.strip().strip('"').split("~")
        if len(fields) < 4:
            continue
        code = fields[2].strip()
        price = _float(fields[3])
        if not code or price is None or price <= 0:
            continue
        out[code] = {"name": fields[1].strip(), "price": price}
    return out


def _fetch_dividends(symbols: list[str]) -> dict[str, list[dict]]:
    if not symbols:
        return {}
    filter_str = "(" + ",".join(f'"{symbol}"' for symbol in symbols) + ")"
    payload = market_get(
        _BONUS_URL,
        host_key="datacenter-web.eastmoney.com",
        params={
            "reportName": "RPT_SHAREBONUS_DET",
            "columns": _BONUS_COLUMNS,
            "filter": f"(SECURITY_CODE in {filter_str})",
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "pageNumber": 1,
            "pageSize": 1000,
        },
        headers=_BONUS_HEADERS,
        parse="json",
        timeout=20.0,
        total_timeout=40.0,
        log_label="东财个股分红明细",
    )
    result = payload.get("result") if isinstance(payload, dict) else None
    data = result.get("data") if isinstance(result, dict) else None
    if not isinstance(data, list):
        return {}
    out: dict[str, list[dict]] = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        code = str(row.get("SECURITY_CODE") or "").strip()
        if not code:
            continue
        out.setdefault(code, []).append(row)
    return out


def _load_metrics(symbols: list[str], *, force: bool) -> dict[str, dict[str, Any]]:
    if not symbols:
        return {}
    key = _cache_key(symbols)
    if not force:
        cached = _store.get(key)
        if isinstance(cached, dict):
            return cached

    previous = _store.get(key, allow_stale=True)
    prices = _fetch_prices(symbols)
    dividends = _fetch_dividends(symbols)
    if not prices and not dividends:
        return previous if isinstance(previous, dict) else {}

    today = _now_cn().date()
    metrics: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        quote = prices.get(symbol) or {}
        metrics[symbol] = compute_metrics(
            symbol, quote.get("price"), dividends.get(symbol) or [], today
        )
        metrics[symbol]["name"] = quote.get("name") or ""
    _store.set(key, metrics)
    return metrics


def _seed_from_holdings(db: Session) -> int:
    stocks = (
        db.query(Stock)
        .join(Position, Position.stock_id == Stock.id)
        .filter(Stock.market == "CN")
        .order_by(Stock.sort_order.asc(), Stock.id.asc())
        .all()
    )
    created = 0
    seen: set[str] = set()
    for stock in stocks:
        symbol = str(stock.symbol or "").strip()
        if symbol in seen or not is_watchable_symbol(symbol):
            continue
        seen.add(symbol)
        db.add(
            DividendWatchItem(
                symbol=symbol,
                name=stock.name or "",
                market="CN",
                sort_order=created,
            )
        )
        created += 1
    return created


def ensure_seeded(db: Session) -> None:
    marker = (
        db.query(AppSettings).filter(AppSettings.key == _SEED_MARKER_KEY).first()
    )
    if marker is not None:
        return
    created = _seed_from_holdings(db)
    if created:
        db.add(
            AppSettings(
                key=_SEED_MARKER_KEY,
                value="1",
                description="股息率监控列表已按持仓 A 股初始化",
            )
        )
        db.commit()


def list_items(db: Session) -> list[DividendWatchItem]:
    ensure_seeded(db)
    return (
        db.query(DividendWatchItem)
        .order_by(DividendWatchItem.sort_order.asc(), DividendWatchItem.id.asc())
        .all()
    )


def _resolve_name(db: Session, symbol: str) -> str:
    stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.market == "CN").first()
    if stock is not None and stock.name:
        return stock.name
    price = _fetch_prices([symbol]).get(symbol)
    return (price or {}).get("name") or symbol


def add_item(
    db: Session, symbol: str, name: str = "", market: str = "CN"
) -> DividendWatchItem:
    code = str(symbol or "").strip()
    if market and market.upper() != "CN":
        raise DividendWatchError("目前仅支持添加 A 股")
    if not is_watchable_symbol(code):
        raise DividendWatchError("请输入 6 位 A 股代码（不含 ETF）")
    existing = db.query(DividendWatchItem).filter(DividendWatchItem.symbol == code).first()
    if existing is not None:
        raise DividendWatchExists("该股票已在监控列表中")
    max_order = (
        db.query(DividendWatchItem.sort_order)
        .order_by(DividendWatchItem.sort_order.desc())
        .first()
    )
    item = DividendWatchItem(
        symbol=code,
        name=(name or "").strip() or _resolve_name(db, code),
        market="CN",
        sort_order=(max_order[0] + 1) if max_order and max_order[0] is not None else 0,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


_UNSET = object()


def update_item(
    db: Session,
    item_id: int,
    committed_payout_ratio: float | None | object = _UNSET,
    committed_expiry_year: int | None | object = _UNSET,
) -> DividendWatchItem:
    item = db.get(DividendWatchItem, item_id)
    if item is None:
        raise DividendWatchNotFound("监控项不存在")
    if committed_payout_ratio is not _UNSET:
        if committed_payout_ratio is not None and not (
            0 <= committed_payout_ratio <= 100
        ):
            raise DividendWatchError("承诺分红比例应在 0–100 之间")
        item.committed_payout_ratio = (
            round(committed_payout_ratio, 2)
            if committed_payout_ratio is not None
            else None
        )
    if committed_expiry_year is not _UNSET:
        if committed_expiry_year is not None and not (
            isinstance(committed_expiry_year, int)
            and 2000 <= committed_expiry_year <= 2100
        ):
            raise DividendWatchError("承诺到期年份应在 2000–2100 之间")
        item.committed_expiry_year = committed_expiry_year
    db.commit()
    db.refresh(item)
    return item


def remove_item(db: Session, item_id: int) -> None:
    item = db.get(DividendWatchItem, item_id)
    if item is None:
        raise DividendWatchNotFound("监控项不存在")
    db.delete(item)
    db.commit()


def _row_payload(
    item: DividendWatchItem, metrics: dict[str, Any]
) -> dict[str, Any]:
    return {
        "id": item.id,
        "symbol": item.symbol,
        "name": item.name or metrics.get("name") or item.symbol,
        "market": item.market,
        "price": metrics.get("price"),
        "dividend_per_share_ttm": metrics.get("dividend_per_share_ttm"),
        "dividend_yield": metrics.get("dividend_yield"),
        "payout_ratio": metrics.get("payout_ratio"),
        "payout_year": metrics.get("payout_year"),
        "committed_payout_ratio": item.committed_payout_ratio,
        "committed_expiry_year": item.committed_expiry_year,
    }


def get_payload(db: Session, *, force: bool = False) -> dict[str, Any]:
    items = list_items(db)
    symbols = [item.symbol for item in items]
    with _lock:
        metrics = _load_metrics(symbols, force=force)
    rows = [_row_payload(item, metrics.get(item.symbol) or {}) for item in items]
    as_of = _now_cn().date().isoformat()
    return {
        "group": DIVIDEND_WATCH_GROUP_ID,
        "group_label": "股息率监控",
        "scope": "持仓与自选 A 股的股息率、实际分红比例与承诺分红比例",
        "as_of": as_of,
        "rows": rows,
        "sources": [
            {
                "id": "eastmoney_bonus",
                "name": "东方财富 · 分红送配",
                "url": "https://data.eastmoney.com/yjfp/",
                "cadence": "日度",
                "start": None,
                "latest": as_of,
            },
            {
                "id": "tencent_quote",
                "name": "腾讯财经 · 实时行情",
                "url": "https://gu.qq.com/",
                "cadence": "实时",
                "start": None,
                "latest": as_of,
            },
        ],
        "coverage": {
            "trading_days": len(rows),
            "target": len(rows),
            "complete": True,
        },
    }
