"""申万一级行业日度股息率。

复用申万宏源指数分析接口，按 ``一级行业`` 拉取 31 个一级行业指数的日度
估值数据，取其中 ``dp`` 字段作为该行业整体法股息率（百分数）。

口径说明：
- 行业分类为申万 2021 版一级行业，共 31 个。
- 股息率为整体法（按指数成分股总股本计算），与成分股口径可能存在差异。
- 只取近 5 年，避免早期行业分类调整造成口径不一致。
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.modules.market.dividend_yield_service import (
    _SW_URL,
    _fetch_sw_index,
    _percentile,
    _prior_value,
)
from src.modules.market.etf_share_service import _require_group
from src.modules.market.statistics_store import StatisticsStore, merge_mappings

logger = logging.getLogger(__name__)

SECTOR_DIVIDEND_YIELD_GROUP_ID = "sectorDividendYield"

_CN_TZ = ZoneInfo("Asia/Shanghai")
_CACHE_TTL_S = 6 * 3600
_LOOKBACK_DAYS = 365 * 5 + 7
_FETCH_WORKERS = 6
_FETCH_MIN_INTERVAL_S = 0.2

INDUSTRIES: tuple[tuple[str, str], ...] = (
    ("801010", "农林牧渔"),
    ("801030", "基础化工"),
    ("801040", "钢铁"),
    ("801050", "有色金属"),
    ("801080", "电子"),
    ("801110", "家用电器"),
    ("801120", "食品饮料"),
    ("801130", "纺织服饰"),
    ("801140", "轻工制造"),
    ("801150", "医药生物"),
    ("801160", "公用事业"),
    ("801170", "交通运输"),
    ("801180", "房地产"),
    ("801200", "商贸零售"),
    ("801210", "社会服务"),
    ("801230", "综合"),
    ("801710", "建筑材料"),
    ("801720", "建筑装饰"),
    ("801730", "电力设备"),
    ("801740", "国防军工"),
    ("801750", "计算机"),
    ("801760", "传媒"),
    ("801770", "通信"),
    ("801780", "银行"),
    ("801790", "非银金融"),
    ("801880", "汽车"),
    ("801890", "机械设备"),
    ("801950", "煤炭"),
    ("801960", "石油石化"),
    ("801970", "环保"),
    ("801980", "美容护理"),
)

_store = StatisticsStore(
    namespace=SECTOR_DIVIDEND_YIELD_GROUP_ID, default_ttl_sec=_CACHE_TTL_S
)
_lock = threading.Lock()


def _now_cn() -> datetime:
    return datetime.now(_CN_TZ)


def _fetch_industry(code: str, start: str, end: str) -> dict[str, float]:
    return _fetch_sw_index(
        "一级行业",
        code,
        start,
        end,
        min_interval_s=_FETCH_MIN_INTERVAL_S,
    )


def _load_industry_rows(
    start_text: str, end_text: str, *, force: bool
) -> dict[str, dict[str, float]]:
    results: dict[str, dict[str, float]] = {}
    previous: dict[str, dict[str, float]] = {}
    pending: list[str] = []
    for code, _ in INDUSTRIES:
        if not force:
            cached = _store.get(f"industry:{code}")
            if isinstance(cached, dict):
                results[code] = cached
                continue
        stale = _store.get(f"industry:{code}", allow_stale=True)
        previous[code] = stale if isinstance(stale, dict) else {}
        pending.append(code)

    if not pending:
        return results

    def fetch(code: str) -> tuple[str, dict[str, float]]:
        try:
            return code, _fetch_industry(code, start_text, end_text)
        except Exception as exc:
            logger.warning("[行业股息率] %s 抓取失败: %s", code, exc)
            return code, {}

    with ThreadPoolExecutor(max_workers=min(_FETCH_WORKERS, len(pending))) as pool:
        incoming = dict(pool.map(fetch, pending))

    for code in pending:
        fresh = incoming.get(code) or {}
        merged = merge_mappings(previous[code], fresh) if fresh else previous[code]
        if fresh:
            _store.set(f"industry:{code}", merged)
        results[code] = merged
    return results


def load_rows(*, force: bool = False) -> dict[str, Any]:
    with _lock:
        end = _now_cn().date()
        start = end - timedelta(days=_LOOKBACK_DAYS)
        start_text, end_text = start.isoformat(), end.isoformat()
        industries = _load_industry_rows(start_text, end_text, force=force)
        return {"industries": industries, "start": start_text, "end": end_text}


def _build_metric(
    code: str,
    name: str,
    dates: list[str],
    values: list[float | None],
) -> dict[str, Any] | None:
    latest: float | None = None
    latest_date: str | None = None
    for index in range(len(values) - 1, -1, -1):
        value = values[index]
        if value is not None:
            latest = value
            latest_date = dates[index]
            break
    if latest is None or latest_date is None:
        return None
    prior = _prior_value(dates, values, latest_date)
    delta = round(latest - prior, 4) if prior is not None else None
    delta_pct = (
        round(delta / prior * 100, 4)
        if delta is not None and prior
        else None
    )
    return {
        "id": code,
        "label": name,
        "unit": "%",
        "axis": "left",
        "latest": round(latest, 4),
        "latest_date": latest_date,
        "prior": round(prior, 4) if prior is not None else None,
        "delta": delta,
        "delta_pct": delta_pct,
        "percentile": _percentile(values, latest),
    }


def _empty_payload() -> dict[str, Any]:
    return {
        "group": SECTOR_DIVIDEND_YIELD_GROUP_ID,
        "group_label": "行业股息率",
        "scope": "申万一级行业整体法股息率（近5年）",
        "as_of": None,
        "dates": [],
        "metrics": [],
        "series": {},
        "sources": [
            {
                "id": "swsresearch",
                "name": "申万宏源研究 · 指数分析",
                "url": _SW_URL,
                "cadence": "日度",
                "start": None,
                "latest": None,
            }
        ],
        "coverage": {"trading_days": 0, "target": 0, "complete": True},
    }


def build_payload(industries: dict[str, dict[str, float]]) -> dict[str, Any]:
    if not industries:
        return _empty_payload()

    dates = sorted({day for rows in industries.values() for day in rows})
    if not dates:
        return _empty_payload()

    series: dict[str, list[float | None]] = {}
    metrics: list[dict[str, Any]] = []
    for code, name in INDUSTRIES:
        rows = industries.get(code)
        if not rows:
            continue
        values = [rows.get(day) for day in dates]
        series[code] = values
        metric = _build_metric(code, name, dates, values)
        if metric is not None:
            metrics.append(metric)

    return {
        "group": SECTOR_DIVIDEND_YIELD_GROUP_ID,
        "group_label": "行业股息率",
        "scope": "申万一级行业整体法股息率（近5年）",
        "as_of": dates[-1],
        "dates": dates,
        "metrics": metrics,
        "series": series,
        "sources": [
            {
                "id": "swsresearch",
                "name": "申万宏源研究 · 指数分析",
                "url": _SW_URL,
                "cadence": "日度",
                "start": dates[0],
                "latest": dates[-1],
            }
        ],
        "coverage": {
            "trading_days": len(dates),
            "target": len(dates),
            "complete": True,
        },
    }


def get_curve_payload(
    group_id: str,
    days: int,
    *,
    force: bool = False,
) -> dict[str, Any]:
    _require_group(group_id)
    rows = load_rows(force=force)
    return build_payload(rows.get("industries") or {})
