"""盘中放量簇监测与指数归因。

口径（公开行情代理指标，不等同于真实资金账户）：
- ETF 池：覆盖沪深300、上证50、中证500、中证1000、中证A500、创业板、
  科创50、中证2000 的 15 只代表性宽基 ETF；每分钟成交额由腾讯五日分时
  接口的累计成交额差分得到。
- 基线：所选交易日之前最多 4 个可用交易日、同一分钟的全池成交额均值。
- 放量簇：单分钟成交额 ≥ 1.8 倍基线且超出基线 ≥ 3 亿元，连续分钟合并为
  一簇；按峰值倍数取前 8 簇，用 ①–⑧ 标注，列表按时间排序。
- 归因：簇内各指数类别正超额成交额（max(类别分钟成交额 - 类别基线, 0)）的
  占比作为权重，把簇超额分摊到类别；日合计为各簇分摊之和。
- 指数走势：7 条宽基指数相对昨收的分钟涨跌幅；中证2000 腾讯缺失，尝试
  东方财富兜底，失败则省略该线并提示。
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from src.platform.marketdata.collectors.market_http import market_get

logger = logging.getLogger(__name__)

INTRADAY_FLOW_GROUP_ID = "intradayFlow"

_CN_TZ = ZoneInfo("Asia/Shanghai")
_DAY_URL = "https://web.ifzq.gtimg.cn/appstock/app/day/query"
_EASTMONEY_TRENDS_URL = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
_TENCENT_HEADERS = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}
_EASTMONEY_HEADERS = {"Referer": "https://quote.eastmoney.com/", "User-Agent": "Mozilla/5.0"}

RATIO_THRESHOLD = 1.8
EXCESS_THRESHOLD_YI = 3.0
MAX_CLUSTERS = 8
MAX_BASELINE_DAYS = 4
_EM_ZZ2000_KEY = "em:932000"

_RAW_TTL_TRADING = 25.0
_RAW_TTL_IDLE = 300.0
_EMPTY_TTL = 10.0
_PAYLOAD_TTL_TRADING = 20.0
_PAYLOAD_TTL_IDLE = 180.0

CLUSTER_LABELS = "①②③④⑤⑥⑦⑧"


@dataclass(frozen=True, slots=True)
class PoolFund:
    code: str
    name: str
    category: str


@dataclass(frozen=True, slots=True)
class IndexDef:
    code: str
    name: str
    symbol: str
    eastmoney_secid: str | None = None


ATTRIBUTION_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("hs300", "沪深300"),
    ("a500", "中证A500"),
    ("cyb", "创业板"),
    ("kc50", "科创50"),
    ("zz1000", "中证1000"),
    ("zz2000", "中证2000"),
    ("zz500", "中证500"),
    ("sz50", "上证50"),
)
CATEGORY_LABELS: dict[str, str] = dict(ATTRIBUTION_CATEGORIES)

ETF_POOL: tuple[PoolFund, ...] = (
    PoolFund("510300", "沪深300ETF华泰柏瑞", "hs300"),
    PoolFund("510310", "沪深300ETF易方达", "hs300"),
    PoolFund("510330", "沪深300ETF华夏", "hs300"),
    PoolFund("159919", "沪深300ETF嘉实", "hs300"),
    PoolFund("510050", "上证50ETF华夏", "sz50"),
    PoolFund("510500", "中证500ETF南方", "zz500"),
    PoolFund("512100", "中证1000ETF南方", "zz1000"),
    PoolFund("159845", "中证1000ETF华夏", "zz1000"),
    PoolFund("159915", "创业板ETF易方达", "cyb"),
    PoolFund("588000", "科创50ETF华夏", "kc50"),
    PoolFund("588080", "科创50ETF易方达", "kc50"),
    PoolFund("563360", "中证A500ETF华泰柏瑞", "a500"),
    PoolFund("159338", "中证A500ETF国泰", "a500"),
    PoolFund("563300", "中证2000ETF华泰柏瑞", "zz2000"),
    PoolFund("159531", "中证2000ETF南方", "zz2000"),
)

INDEX_DEFS: tuple[IndexDef, ...] = (
    IndexDef("000001", "上证指数", "sh000001"),
    IndexDef("000300", "沪深300", "sh000300"),
    IndexDef("000905", "中证500", "sh000905"),
    IndexDef("399006", "创业板指", "sz399006"),
    IndexDef("000852", "中证1000", "sh000852"),
    IndexDef("000688", "科创50", "sh000688"),
    IndexDef("932000", "中证2000", "sh932000", "2.932000"),
)

_INDEX_BY_CODE: dict[str, IndexDef] = {item.code: item for item in INDEX_DEFS}


def _session_times() -> tuple[str, ...]:
    out: list[str] = []
    for start_h, start_m, end_h, end_m in ((9, 30, 11, 30), (13, 0, 15, 0)):
        hour, minute = start_h, start_m
        while (hour, minute) <= (end_h, end_m):
            out.append(f"{hour:02d}:{minute:02d}")
            minute += 1
            if minute == 60:
                hour += 1
                minute = 0
    return tuple(out)


SESSION_TIMES: tuple[str, ...] = _session_times()
_SESSION_INDEX: dict[str, int] = {item: index for index, item in enumerate(SESSION_TIMES)}


@dataclass(slots=True)
class ParsedDay:
    prices: dict[str, float]
    amounts: dict[str, float]


class InvalidFlowDate(ValueError):
    """请求日期不在可用的五日分时窗口内。"""


_raw_lock = threading.Lock()
_raw_cache: dict[str, tuple[float, tuple[dict[str, ParsedDay], float | None], bool]] = {}
_payload_lock = threading.Lock()
_payload_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _now_cn() -> datetime:
    return datetime.now(_CN_TZ)


def _float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _round(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _trading_window(now: datetime) -> bool:
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return 9 * 60 + 15 <= minutes <= 15 * 60 + 10


def _raw_ttl() -> float:
    return _RAW_TTL_TRADING if _trading_window(_now_cn()) else _RAW_TTL_IDLE


def _payload_ttl() -> float:
    return _PAYLOAD_TTL_TRADING if _trading_window(_now_cn()) else _PAYLOAD_TTL_IDLE


def clear_cache() -> None:
    with _raw_lock:
        _raw_cache.clear()
    with _payload_lock:
        _payload_cache.clear()


def _normalize_time(raw: str) -> str | None:
    text = raw.strip()
    if len(text) == 4 and text.isdigit():
        return f"{text[:2]}:{text[2:]}"
    if len(text) == 5 and text[2] == ":" and text.replace(":", "").isdigit():
        return text
    return None


def _normalize_date(raw: str) -> str | None:
    text = raw.strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _tencent_symbol(code: str) -> str:
    return ("sh" if code.startswith(("5", "6", "9")) else "sz") + code


def parse_tencent_days(
    payload: Any, symbol: str
) -> tuple[dict[str, ParsedDay], float | None]:
    """解析腾讯五日分时：裁掉 15:00 之后记录，累计成交额差分为分钟成交额。"""
    if not isinstance(payload, dict):
        return {}, None
    data = payload.get("data")
    if not isinstance(data, dict):
        return {}, None
    node = data.get(symbol)
    if not isinstance(node, dict):
        return {}, None

    prev_close: float | None = None
    qt = node.get("qt")
    if isinstance(qt, dict):
        quote = qt.get(symbol)
        if isinstance(quote, list) and len(quote) > 4:
            value = _float(quote[4])
            if value is not None and value > 0:
                prev_close = value

    days_out: dict[str, ParsedDay] = {}
    raw_days = node.get("data")
    if not isinstance(raw_days, list):
        return {}, prev_close
    for raw_day in raw_days:
        if not isinstance(raw_day, dict):
            continue
        day = _normalize_date(str(raw_day.get("date") or ""))
        rows = raw_day.get("data")
        if not day or not isinstance(rows, list):
            continue
        prices: dict[str, float] = {}
        amounts: dict[str, float] = {}
        previous_cum = 0.0
        for row in rows:
            if not isinstance(row, str):
                continue
            parts = row.split()
            if len(parts) < 4:
                continue
            clock = _normalize_time(parts[0])
            if clock is None or clock not in _SESSION_INDEX:
                continue
            price = _float(parts[1])
            cum_amount = _float(parts[3])
            if price is None or price <= 0 or cum_amount is None:
                continue
            delta = cum_amount - previous_cum
            if delta < 0:
                delta = cum_amount
            previous_cum = cum_amount
            prices[clock] = price
            amounts[clock] = delta
        if prices:
            days_out[day] = ParsedDay(prices=prices, amounts=amounts)
    return days_out, prev_close


def fetch_tencent_day(symbol: str) -> Any | None:
    return market_get(
        _DAY_URL,
        host_key="ifzq.gtimg.cn",
        params={"code": symbol},
        headers=_TENCENT_HEADERS,
        parse="json",
        timeout=8.0,
        retries=1,
        total_timeout=16.0,
        min_interval_s=0.05,
        log_label=f"盘中放量分时 {symbol}",
    )


def fetch_eastmoney_index(secid: str) -> Any | None:
    return market_get(
        _EASTMONEY_TRENDS_URL,
        host_key="push2his.eastmoney.com",
        params={
            "secid": secid,
            "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
            "ndays": 5,
            "iscr": 0,
        },
        headers=_EASTMONEY_HEADERS,
        parse="json",
        timeout=4.0,
        retries=0,
        total_timeout=5.0,
        min_interval_s=0.1,
        force_ipv4=True,
        log_label=f"盘中放量指数分时 {secid}",
    )


def parse_eastmoney_days(
    payload: Any,
) -> tuple[dict[str, ParsedDay], float | None]:
    """解析东方财富 trends2 分钟线，用于中证2000 指数兜底。"""
    if not isinstance(payload, dict):
        return {}, None
    data = payload.get("data")
    if not isinstance(data, dict):
        return {}, None
    prev_close = _float(data.get("preClose"))
    trends = data.get("trends")
    if not isinstance(trends, list):
        return {}, prev_close

    days_out: dict[str, ParsedDay] = {}
    for row in trends:
        if not isinstance(row, str):
            continue
        parts = row.split(",")
        if len(parts) < 3:
            continue
        stamp = parts[0].split()
        day = _normalize_date(stamp[0] if stamp else "")
        clock = _normalize_time(stamp[1] if len(stamp) > 1 else "")
        price = _float(parts[2])
        if not day or clock is None or clock not in _SESSION_INDEX:
            continue
        if price is None or price <= 0:
            continue
        day_data = days_out.setdefault(day, ParsedDay(prices={}, amounts={}))
        day_data.prices[clock] = price
    return {day: data for day, data in days_out.items() if data.prices}, prev_close


def _load_tencent(symbol: str, *, force: bool) -> tuple[dict[str, ParsedDay], float | None]:
    now = time.monotonic()
    with _raw_lock:
        cached = _raw_cache.get(symbol)
    if not force and cached is not None:
        fetched_at, parsed, has_data = cached
        ttl = _raw_ttl() if has_data else _EMPTY_TTL
        if now - fetched_at < ttl:
            return parsed
    payload = fetch_tencent_day(symbol)
    parsed = parse_tencent_days(payload, symbol)
    has_data = bool(parsed[0])
    with _raw_lock:
        _raw_cache[symbol] = (time.monotonic(), parsed, has_data)
    return parsed


def _load_eastmoney_zz2000(*, force: bool) -> tuple[dict[str, ParsedDay], float | None]:
    now = time.monotonic()
    with _raw_lock:
        cached = _raw_cache.get(_EM_ZZ2000_KEY)
    if not force and cached is not None:
        fetched_at, parsed, has_data = cached
        ttl = _raw_ttl() if has_data else _EMPTY_TTL
        if now - fetched_at < ttl:
            return parsed
    payload = fetch_eastmoney_index("2.932000")
    parsed = parse_eastmoney_days(payload)
    has_data = bool(parsed[0])
    with _raw_lock:
        _raw_cache[_EM_ZZ2000_KEY] = (time.monotonic(), parsed, has_data)
    return parsed


def _daily_aggregate(
    parsed: dict[str, dict[str, ParsedDay]],
    codes: Iterable[str],
    target_date: str,
) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    totals: dict[str, float] = {}
    categories: dict[str, dict[str, float]] = {}
    pool_by_code = {fund.code: fund for fund in ETF_POOL}
    for code in codes:
        days = parsed.get(code)
        if not days or target_date not in days:
            continue
        category = pool_by_code[code].category
        cat_bucket = categories.setdefault(category, {})
        for clock, amount in days[target_date].amounts.items():
            totals[clock] = totals.get(clock, 0.0) + amount
            cat_bucket[clock] = cat_bucket.get(clock, 0.0) + amount
    return totals, categories


def _mean_baseline(prior_days: list[dict[str, float]], clock: str) -> float:
    values = [day[clock] for day in prior_days if clock in day]
    if not values:
        return 0.0
    return sum(values) / len(values)


def _build_index_payload(
    index_days: dict[str, dict[str, ParsedDay]],
    prev_closes: dict[str, float | None],
    selected_date: str,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    indices: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    all_index_dates = sorted(
        {day for days in index_days.values() for day in days}
    )
    latest_date = all_index_dates[-1] if all_index_dates else None

    for definition in INDEX_DEFS:
        days = index_days.get(definition.code)
        if not days or selected_date not in days:
            missing.append({"code": definition.code, "name": definition.name})
            continue
        day_data = days[selected_date]
        prev_close: float | None = None
        if selected_date == latest_date:
            candidate = prev_closes.get(definition.code)
            if candidate is not None and candidate > 0:
                prev_close = candidate
        if prev_close is None:
            prior_dates = sorted(day for day in days if day < selected_date)
            if prior_dates:
                prior = days[prior_dates[-1]]
                last_clock = max(
                    prior.prices, key=lambda item: _SESSION_INDEX.get(item, -1)
                )
                price = prior.prices[last_clock]
                if price > 0:
                    prev_close = price
        if prev_close is None or prev_close <= 0:
            missing.append({"code": definition.code, "name": definition.name})
            continue
        points: list[list[Any]] = []
        for clock in SESSION_TIMES:
            price = day_data.prices.get(clock)
            if price is None or price <= 0:
                continue
            points.append([clock, round((price / prev_close - 1.0) * 100.0, 4)])
        if len(points) < 2:
            missing.append({"code": definition.code, "name": definition.name})
            continue
        indices.append(
            {
                "code": definition.code,
                "name": definition.name,
                "prev_close": round(prev_close, 4),
                "points": points,
                "last_change_pct": points[-1][1],
            }
        )
    return indices, missing


def _select_dates(
    all_dates: list[str], requested_date: str | None
) -> tuple[str, list[str]]:
    if not all_dates:
        if requested_date:
            raise InvalidFlowDate("所选日期暂无分时数据")
        return "", []
    selectable = all_dates[1:][-4:] if len(all_dates) > 1 else all_dates[:]
    if requested_date:
        try:
            normalized = date.fromisoformat(requested_date).isoformat()
        except ValueError as exc:
            raise InvalidFlowDate("日期格式应为 YYYY-MM-DD") from exc
        if normalized not in all_dates:
            raise InvalidFlowDate("所选日期不在五日分时数据窗口内")
        return normalized, selectable
    return selectable[-1], selectable


def compute_payload(
    etf_days: dict[str, dict[str, ParsedDay]],
    index_days: dict[str, dict[str, ParsedDay]],
    prev_closes: dict[str, float | None],
    *,
    requested_date: str | None = None,
    missing_funds: list[str] | None = None,
) -> dict[str, Any]:
    """由已解析的五日分时计算放量簇、归因与指数走势，纯函数便于测试。"""
    all_dates = sorted(
        {
            day
            for source in (etf_days, index_days)
            for days in source.values()
            for day in days
        }
    )
    selected_date, selectable_dates = _select_dates(all_dates, requested_date)

    pool_codes = [fund.code for fund in ETF_POOL]
    pool_days = [code for code in pool_codes if etf_days.get(code)]
    current_totals, current_categories = _daily_aggregate(
        etf_days, pool_days, selected_date
    )
    prior_dates = [day for day in all_dates if day < selected_date][-MAX_BASELINE_DAYS:]
    prior_totals: list[dict[str, float]] = []
    prior_categories: list[dict[str, dict[str, float]]] = []
    for prior_date in prior_dates:
        day_totals, day_categories = _daily_aggregate(etf_days, pool_codes, prior_date)
        if day_totals:
            prior_totals.append(day_totals)
            prior_categories.append(day_categories)

    if current_totals:
        selected_times = [
            clock for clock in SESSION_TIMES if clock in current_totals
        ]
    else:
        index_times = {
            clock
            for days in index_days.values()
            for day_data in [days.get(selected_date)]
            if day_data
            for clock in day_data.prices
        }
        selected_times = [clock for clock in SESSION_TIMES if clock in index_times]

    excess_threshold = EXCESS_THRESHOLD_YI * 1e8
    series: list[dict[str, Any]] = []
    raw_minutes: list[dict[str, Any]] = []
    for clock in selected_times:
        amount = current_totals.get(clock, 0.0)
        baseline = _mean_baseline(prior_totals, clock)
        ratio = amount / baseline if baseline > 0 else None
        excess = amount - baseline
        qualified = bool(
            ratio is not None
            and ratio >= RATIO_THRESHOLD
            and excess >= excess_threshold
        )
        raw_minutes.append(
            {
                "time": clock,
                "amount": amount,
                "baseline": baseline,
                "ratio": ratio,
                "excess": excess,
                "qualified": qualified,
            }
        )
        series.append(
            {
                "time": clock,
                "amount_yi": _round(amount / 1e8),
                "baseline_yi": _round(baseline / 1e8),
                "ratio": _round(ratio, 2) if ratio is not None else None,
                "excess_yi": _round(excess / 1e8),
                "qualified": qualified,
            }
        )

    net_excess_raw = sum(
        max(item["amount"] - item["baseline"], 0.0) for item in raw_minutes
    )

    raw_clusters: list[dict[str, Any]] = []
    cursor = 0
    while cursor < len(raw_minutes):
        if not raw_minutes[cursor]["qualified"]:
            cursor += 1
            continue
        end = cursor
        while end + 1 < len(raw_minutes) and raw_minutes[end + 1]["qualified"]:
            end += 1
        minutes = raw_minutes[cursor : end + 1]
        cluster_amount = sum(item["amount"] for item in minutes)
        cluster_baseline = sum(item["baseline"] for item in minutes)
        cluster_excess = sum(
            max(item["amount"] - item["baseline"], 0.0) for item in minutes
        )
        peak = max(
            (item for item in minutes if item["ratio"] is not None),
            key=lambda item: item["ratio"],
        )

        category_weights: dict[str, float] = {}
        for category, _label in ATTRIBUTION_CATEGORIES:
            weight = 0.0
            for item in minutes:
                clock = item["time"]
                amount = current_categories.get(category, {}).get(clock, 0.0)
                baseline_values = [
                    day_categories.get(category, {}).get(clock)
                    for day_categories in prior_categories
                ]
                present = [value for value in baseline_values if value is not None]
                category_baseline = (
                    sum(present) / len(present) if present else 0.0
                )
                if amount > category_baseline:
                    weight += amount - category_baseline
            if weight > 0:
                category_weights[category] = weight

        weight_total = sum(category_weights.values())
        attribution: list[dict[str, Any]] = []
        allocation_raw: dict[str, float] = {}
        if weight_total > 0 and cluster_excess > 0:
            for category, weight in category_weights.items():
                allocated = cluster_excess * weight / weight_total
                allocation_raw[category] = allocated
                attribution.append(
                    {
                        "category": category,
                        "label": CATEGORY_LABELS[category],
                        "share": _round(weight / weight_total * 100, 1),
                        "amount_yi": _round(allocated / 1e8),
                    }
                )
            attribution.sort(key=lambda item: item["amount_yi"], reverse=True)

        raw_clusters.append(
            {
                "start": minutes[0]["time"],
                "end": minutes[-1]["time"],
                "minutes": len(minutes),
                "amount_yi": cluster_amount / 1e8,
                "baseline_yi": cluster_baseline / 1e8,
                "excess_yi": cluster_excess / 1e8,
                "excess_raw": cluster_excess,
                "peak_ratio": peak["ratio"] or 0.0,
                "peak_time": peak["time"],
                "attribution": attribution,
                "allocation_raw": allocation_raw,
            }
        )
        cursor = end + 1

    total_cluster_count = len(raw_clusters)
    ranked = sorted(
        raw_clusters,
        key=lambda item: (item["peak_ratio"], item["excess_yi"]),
        reverse=True,
    )[:MAX_CLUSTERS]
    for rank, cluster in enumerate(ranked, start=1):
        cluster["rank"] = rank
        cluster["label"] = CLUSTER_LABELS[rank - 1]
    ranked.sort(key=lambda item: _SESSION_INDEX.get(item["start"], 0))

    clusters: list[dict[str, Any]] = []
    day_allocation: dict[str, float] = {}
    cluster_total_raw = 0.0
    for cluster in ranked:
        cluster_total_raw += cluster["excess_raw"]
        for category, amount in cluster["allocation_raw"].items():
            day_allocation[category] = day_allocation.get(category, 0.0) + amount
        clusters.append(
            {
                "rank": cluster["rank"],
                "label": cluster["label"],
                "start": cluster["start"],
                "end": cluster["end"],
                "minutes": cluster["minutes"],
                "amount_yi": _round(cluster["amount_yi"]),
                "baseline_yi": _round(cluster["baseline_yi"]),
                "excess_yi": _round(cluster["excess_yi"]),
                "peak_ratio": _round(cluster["peak_ratio"], 2),
                "peak_time": cluster["peak_time"],
                "net_excess_share": (
                    _round(cluster["excess_raw"] / net_excess_raw * 100, 1)
                    if net_excess_raw > 0
                    else 0.0
                ),
                "attribution": [
                    {
                        "category": item["category"],
                        "label": item["label"],
                        "share": item["share"],
                        "amount_yi": _round(item["amount_yi"]),
                    }
                    for item in cluster["attribution"]
                ],
            }
        )

    day_total_raw = sum(day_allocation.values())
    attribution_daily: list[dict[str, Any]] = []
    for category, amount in day_allocation.items():
        attribution_daily.append(
            {
                "category": category,
                "label": CATEGORY_LABELS[category],
                "share": _round(amount / day_total_raw * 100, 1)
                if day_total_raw > 0
                else 0.0,
                "amount_yi": _round(amount / 1e8),
            }
        )
    attribution_daily.sort(key=lambda item: item["amount_yi"], reverse=True)

    indices, missing_indices = _build_index_payload(
        index_days, prev_closes, selected_date
    )

    now = _now_cn()
    pool_available = sum(
        1
        for code in pool_codes
        if selected_date in etf_days.get(code, {})
    )
    explicit_missing = set(missing_funds or [])
    missing_pool = [
        fund.code
        for fund in ETF_POOL
        if fund.code in explicit_missing
        or selected_date not in etf_days.get(fund.code, {})
    ]
    is_live = bool(
        selected_date
        and selected_date == now.date().isoformat()
        and _trading_window(now)
    )

    return {
        "group": INTRADAY_FLOW_GROUP_ID,
        "date": selected_date,
        "dates": selectable_dates,
        "updated_at": now.isoformat(timespec="seconds"),
        "is_live": is_live,
        "times": selected_times,
        "indices": indices,
        "series": series,
        "clusters": clusters,
        "attribution": attribution_daily,
        "summary": {
            "pool_size": len(ETF_POOL),
            "pool_available": pool_available,
            "cluster_count": len(clusters),
            "total_clusters": total_cluster_count,
            "cluster_total_yi": _round(cluster_total_raw / 1e8),
            "net_excess_yi": _round(net_excess_raw / 1e8),
            "cluster_share_of_net_excess": _round(
                cluster_total_raw / net_excess_raw * 100, 1
            )
            if net_excess_raw > 0
            else 0.0,
            "ratio_threshold": RATIO_THRESHOLD,
            "excess_threshold_yi": EXCESS_THRESHOLD_YI,
            "baseline_days": len(prior_totals),
        },
        "missing_indices": missing_indices,
        "missing_funds": missing_pool,
    }


def collect_payload(
    requested_date: str | None = None, *, force: bool = False
) -> dict[str, Any]:
    """抓取 ETF 池与指数五日分时并计算监测载荷。"""
    symbols: dict[str, str] = {
        fund.code: _tencent_symbol(fund.code) for fund in ETF_POOL
    }
    for definition in INDEX_DEFS:
        if definition.eastmoney_secid is None:
            symbols[definition.code] = definition.symbol

    etf_days: dict[str, dict[str, ParsedDay]] = {}
    index_days: dict[str, dict[str, ParsedDay]] = {}
    prev_closes: dict[str, float | None] = {}
    missing_funds: list[str] = []

    with ThreadPoolExecutor(max_workers=5) as executor:
        future_map = {
            executor.submit(_load_tencent, symbol, force=force): code
            for code, symbol in symbols.items()
        }
        em_future = executor.submit(_load_eastmoney_zz2000, force=force)
        for future in as_completed(future_map):
            code = future_map[future]
            try:
                parsed, prev_close = future.result()
            except Exception as exc:  # noqa: BLE001 - 单个代码失败不影响整体
                logger.warning("[盘中放量] %s 分时抓取失败: %s", code, exc)
                parsed, prev_close = {}, None
            if code in _INDEX_BY_CODE:
                if parsed:
                    index_days[code] = parsed
                if prev_close is not None:
                    prev_closes[code] = prev_close
            else:
                if parsed:
                    etf_days[code] = parsed
                else:
                    missing_funds.append(code)
        try:
            em_parsed, em_prev = em_future.result()
        except Exception as exc:  # noqa: BLE001
            logger.warning("[盘中放量] 中证2000 指数兜底抓取失败: %s", exc)
            em_parsed, em_prev = {}, None
        if em_parsed:
            index_days["932000"] = em_parsed
            prev_closes["932000"] = em_prev

    return compute_payload(
        etf_days,
        index_days,
        prev_closes,
        requested_date=requested_date,
        missing_funds=missing_funds,
    )


def get_payload(
    requested_date: str | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    key = requested_date or "__latest__"
    now = time.monotonic()
    if not force:
        with _payload_lock:
            cached = _payload_cache.get(key)
        if cached is not None and now - cached[0] < _payload_ttl():
            return cached[1]
    payload = collect_payload(requested_date, force=force)
    with _payload_lock:
        _payload_cache[key] = (time.monotonic(), payload)
    return payload


def get_curve_payload(
    _db: Any = None,
    group: str = INTRADAY_FLOW_GROUP_ID,
    days: int = 90,
    *,
    force: bool = False,
    full: bool = False,
) -> dict[str, Any]:
    del group, days, full
    return get_payload(force=force)
