"""厄尔尼诺 / ENSO 监测：NOAA CPC 官方周频、月频与大气耦合指数。

全部源直连抓取（market_get trust_env=False，不遵循代理 env）：
- wksst9120.for：周频 Niño 1+2/3/3.4/4 海温距平（1991-2020 基准）
- rel_wksst9120.txt：周频相对海温距平（扣除热带平均增暖）
- oni.ascii.txt / RONI.ascii.txt：ONI 与 RONI 三月滑动均值（ERSSTv5）
- soi：SOI 南方涛动指数（第 2 张 STANDARDIZED 标准化表；负值对应厄尔尼诺大气响应）
- cpolr.mth.91-20.ascii：中太平洋 OLR 距平（负值表示对流增强）

结果缓存在 statistic_snapshots，单源抓取失败回退各自旧缓存，互不拖累。
"""

from __future__ import annotations

import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from src.modules.market.etf_share_service import _require_group
from src.modules.market.statistics_store import StatisticsStore
from src.platform.marketdata.collectors.market_http import market_get

logger = logging.getLogger(__name__)

ENSO_GROUP_ID = "enso"

_BASE = "https://www.cpc.ncep.noaa.gov/data/indices"
_URLS: dict[str, str] = {
    "wksst": f"{_BASE}/wksst9120.for",
    "rel_wksst": f"{_BASE}/rel_wksst9120.txt",
    "oni": f"{_BASE}/oni.ascii.txt",
    "roni": f"{_BASE}/RONI.ascii.txt",
    "soi": f"{_BASE}/soi",
    "olr": f"{_BASE}/cpolr.mth.91-20.ascii",
}

_CPC_INDICES_PAGE = "https://www.cpc.ncep.noaa.gov/data/indices/"
_ENSO_DISCUSSION_URL = (
    "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_advisory/ensodisc.shtml"
)
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_CACHE_TTL_S = 6 * 3600

_REGIONS = ("nino34", "nino3", "nino4", "nino12")
_SEASON_CENTER_MONTH = {
    "DJF": 1,
    "JFM": 2,
    "FMA": 3,
    "MAM": 4,
    "AMJ": 5,
    "MJJ": 6,
    "JJA": 7,
    "JAS": 8,
    "ASO": 9,
    "SON": 10,
    "OND": 11,
    "NDJ": 12,
}
_MONTH_NUM = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}
_WEEK_DATE_RE = re.compile(r"^(\d{2})([A-Z]{3})(\d{4})\s+(.+)$")
_FLOAT_RE = re.compile(r"-?\d+\.\d+")
_SEASON_LABEL_RE = re.compile(r"^([A-Z]{3})\s+(\d{4})$")

_store = StatisticsStore(namespace=ENSO_GROUP_ID, default_ttl_sec=_CACHE_TTL_S)


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _parse_week_date(raw: str) -> str | None:
    month = _MONTH_NUM.get(raw[2:5].upper())
    if month is None:
        return None
    try:
        day = int(raw[:2])
        year = int(raw[5:])
        if not 1 <= day <= 31:
            return None
        return f"{year:04d}-{month:02d}-{day:02d}"
    except ValueError:
        return None


def _parse_weekly_ssta(text: str) -> dict[str, Any]:
    """解析周频文件：Nino34 两列（SST、SSTA），取每个区域的 SSTA 列。"""
    dates: list[str] = []
    columns: dict[str, list[float]] = {region: [] for region in _REGIONS}
    for line in (text or "").splitlines():
        match = _WEEK_DATE_RE.match(line.strip())
        if not match:
            continue
        day_iso = _parse_week_date(f"{match.group(1)}{match.group(2)}{match.group(3)}")
        if day_iso is None:
            continue
        values = [_to_float(v) for v in _FLOAT_RE.findall(match.group(4))]
        values = [v for v in values if v is not None]
        if len(values) != 8:
            continue
        # 每区 SST, SSTA 相邻：nino12 SSTA=1, nino3 SSTA=3, nino34 SSTA=5, nino4 SSTA=7
        picks = {"nino12": values[1], "nino3": values[3], "nino34": values[5], "nino4": values[7]}
        dates.append(day_iso)
        for region in _REGIONS:
            columns[region].append(round(picks[region], 2))
    return {"dates": dates, "ssta": columns}


def parse_weekly_absolute(text: str) -> dict[str, Any]:
    return _parse_weekly_ssta(text)


def parse_weekly_relative(text: str) -> dict[str, Any]:
    """解析相对周频文件：只有 4 列 SSTA。"""
    dates: list[str] = []
    columns: dict[str, list[float]] = {region: [] for region in _REGIONS}
    for line in (text or "").splitlines():
        match = _WEEK_DATE_RE.match(line.strip())
        if not match:
            continue
        day_iso = _parse_week_date(f"{match.group(1)}{match.group(2)}{match.group(3)}")
        if day_iso is None:
            continue
        values = [_to_float(v) for v in _FLOAT_RE.findall(match.group(4))]
        values = [v for v in values if v is not None]
        if len(values) != 4:
            continue
        picks = {"nino12": values[0], "nino3": values[1], "nino34": values[2], "nino4": values[3]}
        dates.append(day_iso)
        for region in _REGIONS:
            columns[region].append(round(picks[region], 2))
    return {"dates": dates, "ssta": columns}


def _parse_seasonal(text: str) -> list[dict[str, Any]]:
    rows: list[tuple[int, str, float, float | None]] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) not in (3, 4) or not parts[1].isdigit():
            continue
        if parts[0] not in _SEASON_CENTER_MONTH:
            continue
        month = _SEASON_CENTER_MONTH[parts[0]]
        year = int(parts[1])
        if len(parts) == 4:
            total = _to_float(parts[2])
            anom = _to_float(parts[3])
        else:
            total = None
            anom = _to_float(parts[2])
        if anom is None:
            continue
        rows.append((year * 100 + month, f"{parts[0]} {year}", round(anom, 2), total))
    rows.sort(key=lambda item: item[0])
    return [
        {"label": label, "anom": anom, "total": round(total, 2) if total is not None else None}
        for _, label, anom, total in rows
    ]


def parse_oni(text: str) -> dict[str, Any]:
    return {"rows": _parse_seasonal(text)}


def parse_roni(text: str) -> dict[str, Any]:
    return {"rows": _parse_seasonal(text)}


def parse_soi(text: str) -> dict[str, Any]:
    """解析 SOI 第 2 张表（STANDARDIZED 标准化口径），跳过 -999.9 缺失值与预填行。"""
    dates: list[str] = []
    values: list[float] = []
    in_second_table = False
    table_count = 0
    for line in (text or "").splitlines():
        if line.strip().startswith("YEAR"):
            table_count += 1
            in_second_table = table_count == 2
            continue
        if not in_second_table or len(line) < 10 or not line[:4].isdigit():
            continue
        year = int(line[:4])
        for month in range(1, 13):
            chunk = line[4 + (month - 1) * 6 : 4 + month * 6].strip()
            value = _to_float(chunk)
            if value is None or value <= -900:
                continue
            dates.append(f"{year:04d}-{month:02d}")
            values.append(round(value, 2))
    return {"dates": dates, "values": values}


def parse_olr(text: str) -> dict[str, Any]:
    dates: list[str] = []
    values: list[float] = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        year, month = int(parts[0]), int(parts[1])
        value = _to_float(parts[2])
        if not (1 <= month <= 12) or value is None or value <= -900:
            continue
        dates.append(f"{year:04d}-{month:02d}")
        values.append(round(value, 2))
    return {"dates": dates, "values": values}


_PARSERS: dict[str, Callable[[str], dict[str, Any]]] = {
    "wksst": parse_weekly_absolute,
    "rel_wksst": parse_weekly_relative,
    "oni": parse_oni,
    "roni": parse_roni,
    "soi": parse_soi,
    "olr": parse_olr,
}


def _fetch_many(urls: dict[str, str]) -> dict[str, str | None]:
    if not urls:
        return {}
    results: dict[str, str | None] = {}

    def _one(item: tuple[str, str]) -> tuple[str, str | None]:
        key, url = item
        text = market_get(
            url,
            host_key=f"cpc-enso-{key}",
            headers={"User-Agent": _UA},
            min_interval_s=0.0,
            timeout=12.0,
            retries=1,
            total_timeout=25.0,
            log_label=f"ENSO {key}",
            trust_env=False,
        )
        return key, text if isinstance(text, str) and text else None

    with ThreadPoolExecutor(max_workers=min(6, len(urls))) as executor:
        for key, text in executor.map(_one, urls.items()):
            results[key] = text
    return results


def load_data(*, force: bool = False) -> dict[str, dict[str, Any]]:
    pending: dict[str, str] = {}
    data: dict[str, dict[str, Any]] = {}
    for key, url in _URLS.items():
        cached = None if force else _store.get(key)
        if cached and isinstance(cached, dict):
            data[key] = cached
        else:
            pending[key] = url

    fetched = _fetch_many(pending)
    for key, text in fetched.items():
        parsed = _PARSERS[key](text) if text else {}
        if _has_rows(parsed):
            _store.set(key, parsed)
            data[key] = parsed
            continue
        stale = _store.get(key, allow_stale=True)
        if stale and isinstance(stale, dict):
            logger.info("[ENSO] %s 抓取失败，使用旧缓存", key)
            data[key] = stale
        else:
            data[key] = parsed if parsed else {}
    return data


def _has_rows(payload: dict[str, Any]) -> bool:
    if not payload:
        return False
    if "dates" in payload:
        return bool(payload.get("dates"))
    if "rows" in payload:
        return bool(payload.get("rows"))
    return False


def _last_valid(values: list[float | None]) -> tuple[int | None, float | None]:
    for index in range(len(values) - 1, -1, -1):
        value = values[index]
        if isinstance(value, (int, float)) and math.isfinite(value):
            return index, float(value)
    return None, None


def _metric_entry(
    metric_id: str,
    label: str,
    unit: str,
    dates: list[str],
    values: list[float | None],
) -> dict[str, Any] | None:
    index, latest = _last_valid(values)
    if index is None or latest is None:
        return None
    prior = None
    for cursor in range(index - 1, -1, -1):
        candidate = values[cursor]
        if isinstance(candidate, (int, float)) and math.isfinite(candidate):
            prior = float(candidate)
            break
    return {
        "id": metric_id,
        "label": label,
        "unit": unit,
        "latest": round(latest, 2),
        "latest_date": dates[index] if index < len(dates) else None,
        "prior": round(prior, 2) if prior is not None else None,
        "delta": round(latest - prior, 2) if prior is not None else None,
        "delta_pct": None,
    }


def _streak(values: list[float | None], predicate: Callable[[float], bool]) -> int:
    count = 0
    for value in reversed(values):
        if value is None or not predicate(value):
            break
        count += 1
    return count


def build_payload(rows: dict[str, dict[str, Any]], days: int = 90) -> dict[str, Any]:
    group = _require_group(ENSO_GROUP_ID)
    wk = rows.get("wksst") or {}
    rel = rows.get("rel_wksst") or {}
    wk_dates: list[str] = wk.get("dates") or []
    rel_dates: list[str] = rel.get("dates") or []

    all_week_dates = sorted(set(wk_dates) | set(rel_dates))
    wk_index = {d: i for i, d in enumerate(wk_dates)}
    rel_index = {d: i for i, d in enumerate(rel_dates)}
    wk_ssta: dict[str, list[float]] = wk.get("ssta") or {}
    rel_ssta: dict[str, list[float]] = rel.get("ssta") or {}

    weekly_abs: dict[str, list[float | None]] = {}
    weekly_rel: dict[str, list[float | None]] = {}
    for region in _REGIONS:
        abs_vals = wk_ssta.get(region) or []
        rel_vals = rel_ssta.get(region) or []
        weekly_abs[region] = [
            abs_vals[wk_index[d]] if d in wk_index and wk_index[d] < len(abs_vals) else None
            for d in all_week_dates
        ]
        weekly_rel[region] = [
            rel_vals[rel_index[d]] if d in rel_index and rel_index[d] < len(rel_vals) else None
            for d in all_week_dates
        ]

    oni_map = {
        item["label"]: item["anom"]
        for item in (rows.get("oni") or {}).get("rows") or []
        if isinstance(item, dict) and "label" in item
    }
    roni_map = {
        item["label"]: item["anom"]
        for item in (rows.get("roni") or {}).get("rows") or []
        if isinstance(item, dict) and "label" in item
    }

    def _season_sort_key(label: str) -> tuple[int, int]:
        match = _SEASON_LABEL_RE.match(label)
        if not match:
            return (0, 0)
        return (int(match.group(2)), _SEASON_CENTER_MONTH.get(match.group(1), 0))

    season_labels = sorted(set(oni_map) | set(roni_map), key=_season_sort_key)
    oni_series: list[float | None] = [oni_map.get(label) for label in season_labels]
    roni_series: list[float | None] = [roni_map.get(label) for label in season_labels]

    soi_dates: list[str] = (rows.get("soi") or {}).get("dates") or []
    soi_values: list[float | None] = list((rows.get("soi") or {}).get("values") or [])
    olr_dates: list[str] = list((rows.get("olr") or {}).get("dates") or [])
    olr_values: list[float | None] = list((rows.get("olr") or {}).get("values") or [])

    metrics = [
        metric
        for metric in (
            _metric_entry("nino34_abs", "周频 Niño3.4 距平", "°C", all_week_dates, weekly_abs["nino34"]),
            _metric_entry("nino34_rel", "周频相对 Niño3.4", "°C", all_week_dates, weekly_rel["nino34"]),
            _metric_entry("oni", "ONI", "°C", season_labels, oni_series),
            _metric_entry("roni", "RONI", "°C", season_labels, roni_series),
            _metric_entry("soi", "SOI", "", soi_dates, soi_values),
            _metric_entry("olr", "OLR 距平", "W/m²", olr_dates, olr_values),
        )
        if metric is not None
    ]

    as_of_candidates = [m["latest_date"] for m in metrics[:2] if m.get("latest_date")]
    sources = [
        {
            "id": "wksst",
            "name": "NOAA CPC · 周频海温距平 wksst9120（OISST）",
            "url": _URLS["wksst"],
            "cadence": "周度",
            "start": wk_dates[0] if wk_dates else None,
            "latest": wk_dates[-1] if wk_dates else None,
        },
        {
            "id": "rel_wksst",
            "name": "NOAA CPC · 周频相对海温距平（去热带增暖）",
            "url": _URLS["rel_wksst"],
            "cadence": "周度",
            "start": rel_dates[0] if rel_dates else None,
            "latest": rel_dates[-1] if rel_dates else None,
        },
        {
            "id": "oni",
            "name": "NOAA CPC · ONI 海温距平三月滑动均值（ERSSTv5）",
            "url": _URLS["oni"],
            "cadence": "月度",
            "start": next((l for l in season_labels if oni_map.get(l) is not None), None),
            "latest": next((l for l in reversed(season_labels) if oni_map.get(l) is not None), None),
        },
        {
            "id": "roni",
            "name": "NOAA CPC · RONI 相对海温指数（去趋势）",
            "url": _URLS["roni"],
            "cadence": "月度",
            "start": next((l for l in season_labels if roni_map.get(l) is not None), None),
            "latest": next((l for l in reversed(season_labels) if roni_map.get(l) is not None), None),
        },
        {
            "id": "soi",
            "name": "NOAA CPC · SOI 南方涛动指数",
            "url": _URLS["soi"],
            "cadence": "月度",
            "start": soi_dates[0] if soi_dates else None,
            "latest": soi_dates[-1] if soi_dates else None,
        },
        {
            "id": "olr",
            "name": "NOAA CPC · 热带中太平洋 OLR 距平（1991-2020 基准）",
            "url": _URLS["olr"],
            "cadence": "月度",
            "start": olr_dates[0] if olr_dates else None,
            "latest": olr_dates[-1] if olr_dates else None,
        },
    ]

    return {
        "group": group.id,
        "group_label": group.label,
        "scope": "Niño 3.4 周频海温 · ONI/RONI · SOI/OLR 海气耦合监测",
        "as_of": max(as_of_candidates) if as_of_candidates else None,
        "dates": all_week_dates,
        "metrics": metrics,
        "series": {
            "abs_nino34": weekly_abs["nino34"],
            "rel_nino34": weekly_rel["nino34"],
        },
        "sources": sources,
        "coverage": {
            "trading_days": len(all_week_dates),
            "target": len(all_week_dates),
            "complete": True,
        },
        "enso": {
            "weekly": {
                "dates": all_week_dates,
                "abs": weekly_abs,
                "rel": weekly_rel,
            },
            "seasonal": {
                "labels": season_labels,
                "oni": oni_series,
                "roni": roni_series,
                "oni_streak": _streak(oni_series, lambda v: v >= 0.5),
                "lanina_streak": _streak(oni_series, lambda v: v <= -0.5),
            },
            "atmosphere": {
                "soi_dates": soi_dates,
                "soi": soi_values,
                "olr_dates": olr_dates,
                "olr": olr_values,
            },
            "outlook_url": _ENSO_DISCUSSION_URL,
            "indices_page_url": _CPC_INDICES_PAGE,
        },
    }


def get_curve_payload(
    group_id: str,
    days: int = 90,
    *,
    force: bool = False,
) -> dict[str, Any]:
    _require_group(group_id)
    return build_payload(load_data(force=force), days)
