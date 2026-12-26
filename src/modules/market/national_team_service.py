"""国家队 ETF 监控：重仓宽基 ETF 池的份额/净值统计、盘中异动与盘后推送。

数据口径（公开数据无法直接看到国家队账户，以下均为可验证的代理指标）：
- 监控池：中央汇金等国家队定期报告重仓的 11 只宽基 ETF（沪深300×4、上证50、
  中证500、中证1000×2、创业板、科创50×2）。
- 份额：沪深交易所盘后披露的基金份额；规模 = 份额 × 单位净值。
- 估算净申购 = 份额日变化 × 单位净值，作为国家队申赎进出的代理指标。
- 盘中异动：腾讯行情实时价 / 成交额 / 量比 / IOPV，量比或溢价率超过阈值即视为
  疑似大额申购或护盘。
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from sqlalchemy import distinct, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.modules.market import etf_share_service
from src.platform.marketdata.collectors.market_http import market_get
from src.platform.notifications.notifier import NotifierManager
from src.platform.persistence.database import SessionLocal
from src.platform.persistence.models import (
    AppSettings,
    EtfNavSnapshot,
    EtfShareSnapshot,
    NationalTeamAlert,
    NotifyChannel,
)
from src.platform.scheduling.trading_calendar import is_trading_day, market_status

logger = logging.getLogger(__name__)

NATIONAL_TEAM_GROUP_ID = "nationalTeam"
_LEGACY_GROUP = etf_share_service.GroupDef(
    id=NATIONAL_TEAM_GROUP_ID,
    label="国家队 ETF",
    category="market",
    accent="#d97706",
    funds=etf_share_service.NATIONAL_TEAM_FUNDS,
)

_CN_TZ = ZoneInfo("Asia/Shanghai")
_PUBLISH_HOUR = 16
_DIGEST_HOUR = 17
_INLINE_SYNC_DAYS = 5
_RETRY_S = 300
_BACKFILL_RETRY_S = 60

_CONFIG_KEY = "national_team_etf_config"
_DAILY_DIGEST_KEY = "national_team_daily_digest_date"

_QUOTE_URL = "https://qt.gtimg.cn/q="
_QUOTE_HEADERS = {"Referer": "https://gu.qq.com/"}
_NAV_URL = "https://api.fund.eastmoney.com/f10/lsjz"
_NAV_PAGE_SIZE = 20
_NAV_MAX_PAGES = 15
_NAV_HEADERS = {
    "Referer": "https://fundf10.eastmoney.com/",
    "User-Agent": "Mozilla/5.0",
}

FUND_CATEGORIES: dict[str, str] = {
    "510300": "hs300",
    "510310": "hs300",
    "510330": "hs300",
    "159919": "hs300",
    "510050": "sz50",
    "510500": "zz500",
    "512100": "zz1000",
    "159845": "zz1000",
    "159915": "cyb",
    "588000": "kc50",
    "588080": "kc50",
}

CATEGORY_LABELS: dict[str, str] = {
    "hs300": "沪深300",
    "sz50": "上证50",
    "zz500": "中证500",
    "zz1000": "中证1000",
    "cyb": "创业板",
    "kc50": "科创50",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "intraday_alerts": True,
    "post_close_alerts": True,
    "volume_ratio_threshold": 2.5,
    "premium_threshold_pct": 0.35,
    "min_turnover_yi": 10.0,
    "daily_net_buy_threshold_yi": 30.0,
    "cooldown_minutes": 30,
}

_CONFIG_BOUNDS: dict[str, tuple[float, float]] = {
    "volume_ratio_threshold": (1.0, 20.0),
    "premium_threshold_pct": (0.05, 5.0),
    "min_turnover_yi": (0.0, 500.0),
    "daily_net_buy_threshold_yi": (1.0, 2000.0),
    "cooldown_minutes": (1, 480),
}

_attempt_lock = threading.Lock()
_last_attempt: dict[str, float] = {}
_backfill_lock = threading.Lock()
_backfill_running = False
_backfill_blocked_until = 0.0


def _now_cn() -> datetime:
    return datetime.now(_CN_TZ)


def _float(value: Any) -> float | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _claim_attempt(key: str, *, force: bool) -> bool:
    now = time.monotonic()
    with _attempt_lock:
        if not force and now - _last_attempt.get(key, 0.0) < _RETRY_S:
            return False
        _last_attempt[key] = now
        return True


# ── 监控池与配置 ──────────────────────────────────────────────────────


def pool_funds() -> list[dict[str, Any]]:
    group = _LEGACY_GROUP
    out: list[dict[str, Any]] = []
    for fund in group.funds:
        category = FUND_CATEGORIES.get(fund.code, "other")
        out.append(
            {
                "code": fund.code,
                "name": fund.name,
                "category": category,
                "category_label": CATEGORY_LABELS.get(category, category),
                "venue": fund.venue or group.venue,
            }
        )
    return out


def _pool_codes() -> list[str]:
    return [fund["code"] for fund in pool_funds()]


def normalize_config(raw: Any) -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for key in DEFAULT_CONFIG:
            if key in raw and raw[key] is not None:
                config[key] = raw[key]
    for key, default in DEFAULT_CONFIG.items():
        value = config.get(key)
        if isinstance(default, bool):
            if isinstance(value, str):
                config[key] = value.strip().lower() in ("1", "true", "yes", "on")
            else:
                config[key] = bool(value)
        elif isinstance(default, int):
            try:
                config[key] = int(round(float(value)))
            except (TypeError, ValueError):
                config[key] = default
        else:
            try:
                config[key] = float(value)
            except (TypeError, ValueError):
                config[key] = default
    return config


def validate_config_update(updates: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(updates, dict):
        raise ValueError("配置格式无效")
    cleaned: dict[str, Any] = {}
    for key, value in updates.items():
        if key not in DEFAULT_CONFIG:
            continue
        default = DEFAULT_CONFIG[key]
        if isinstance(default, bool):
            cleaned[key] = bool(value)
            continue
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} 需为数字") from exc
        lo, hi = _CONFIG_BOUNDS[key]
        if not (lo <= number <= hi):
            raise ValueError(f"{key} 应在 {lo}–{hi} 之间")
        cleaned[key] = int(round(number)) if isinstance(default, int) else number
    return cleaned


def _get_setting(db: Session, key: str) -> str:
    row = db.query(AppSettings).filter(AppSettings.key == key).first()
    return row.value if row is not None and row.value else ""


def _set_setting(db: Session, key: str, value: str, description: str = "") -> None:
    row = db.query(AppSettings).filter(AppSettings.key == key).first()
    if row is None:
        db.add(AppSettings(key=key, value=value, description=description))
    else:
        row.value = value


def load_config(db: Session) -> dict[str, Any]:
    raw = _get_setting(db, _CONFIG_KEY)
    if not raw:
        return dict(DEFAULT_CONFIG)
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return dict(DEFAULT_CONFIG)
    return normalize_config(parsed)


def save_config(db: Session, updates: dict[str, Any]) -> dict[str, Any]:
    cleaned = validate_config_update(updates)
    config = load_config(db)
    config.update(cleaned)
    _set_setting(
        db,
        _CONFIG_KEY,
        json.dumps(config, ensure_ascii=False),
        "国家队 ETF 监控配置（阈值与开关）",
    )
    db.commit()
    return config


# ── 份额同步 ──────────────────────────────────────────────────────────


def _share_counts(
    db: Session, codes: Iterable[str], start: str, end: str
) -> dict[str, int]:
    rows = (
        db.query(
            EtfShareSnapshot.trade_date,
            func.count(distinct(EtfShareSnapshot.code)),
        )
        .filter(
            EtfShareSnapshot.code.in_(list(codes)),
            EtfShareSnapshot.trade_date >= start,
            EtfShareSnapshot.trade_date <= end,
        )
        .group_by(EtfShareSnapshot.trade_date)
        .all()
    )
    return {row[0]: int(row[1]) for row in rows}


def _sync_sse_day(db: Session, trade_date: str, *, force: bool) -> bool:
    if not _claim_attempt(f"sse:{trade_date}", force=force):
        return False
    result = etf_share_service.fetch_sse_day(trade_date)
    if result is None:
        return False
    return etf_share_service._write_sse_day(db, trade_date, result, force=True)


def _backfill_worker(
    days: tuple[str, ...], sse_count: int, codes: tuple[str, ...]
) -> None:
    global _backfill_running, _backfill_blocked_until
    db = SessionLocal()
    failures = 0
    try:
        for trade_date in days:
            have = (
                db.query(func.count(distinct(EtfShareSnapshot.code)))
                .filter(
                    EtfShareSnapshot.code.in_(codes),
                    EtfShareSnapshot.trade_date == trade_date,
                )
                .scalar()
                or 0
            )
            if have >= sse_count:
                continue
            result = etf_share_service.fetch_sse_day(trade_date)
            if result is None:
                failures += 1
                if failures >= 3:
                    logger.warning("[国家队ETF] 份额历史补齐连续失败，暂停本轮任务")
                    break
                continue
            failures = 0
            etf_share_service._write_sse_day(db, trade_date, result, force=True)
    except Exception:
        logger.exception("[国家队ETF] 份额历史补齐任务异常结束")
    finally:
        db.close()
        with _backfill_lock:
            _backfill_running = False
            if failures:
                _backfill_blocked_until = time.monotonic() + _BACKFILL_RETRY_S


def _start_backfill(
    days: list[str], sse_count: int, codes: tuple[str, ...]
) -> None:
    global _backfill_running
    if not days:
        return
    with _backfill_lock:
        if _backfill_running or time.monotonic() < _backfill_blocked_until:
            return
        _backfill_running = True
    thread = threading.Thread(
        target=_backfill_worker,
        args=(tuple(sorted(days, reverse=True)), sse_count, codes),
        name="national-team-share-backfill",
        daemon=True,
    )
    thread.start()


def sync_shares(
    db: Session,
    targets: list[str],
    *,
    force: bool = False,
    pool: list[dict[str, Any]] | None = None,
    group: etf_share_service.GroupDef | None = None,
) -> None:
    """确保监控池全部 ETF 在目标交易日都有份额快照。"""
    if not targets:
        return
    today = etf_share_service.today_cn().isoformat()
    now = _now_cn()
    selected_pool = pool if pool is not None else pool_funds()
    selected_group = group or _LEGACY_GROUP
    sse_codes = tuple(
        fund["code"] for fund in selected_pool if fund["venue"] != "SZSE"
    )
    szse_codes = tuple(
        fund["code"] for fund in selected_pool if fund["venue"] == "SZSE"
    )
    start, end = targets[0], targets[-1]

    def _due(day: str) -> bool:
        return day < today or (day == today and now.hour >= _PUBLISH_HOUR)

    # 上交所：按单日整表抓取；新加入的代码需要强制回补已有交易日
    sse_counts = _share_counts(db, sse_codes, start, end)
    latest = targets[-1]
    if force:
        if _due(latest):
            _sync_sse_day(db, latest, force=True)
    sse_missing = [
        day
        for day in targets
        if (not force or day != latest)
        and sse_counts.get(day, 0) < len(sse_codes)
        and _due(day)
    ]
    if sse_missing:
        inline = sse_missing[-_INLINE_SYNC_DAYS:]
        for day in reversed(inline):
            _sync_sse_day(db, day, force=False)
        older = sse_missing[:-_INLINE_SYNC_DAYS]
        _start_backfill(older, len(sse_codes), sse_codes)

    # 深交所：一次返回区间内全部交易日的报表
    szse_counts = _share_counts(db, szse_codes, start, end)
    szse_missing = [
        day
        for day in targets
        if szse_counts.get(day, 0) < len(szse_codes) and _due(day)
    ]
    if force:
        recent = targets[-10:]
        chunks = [(recent[0], recent[-1])]
        key_force = True
    else:
        chunks = etf_share_service._szse_chunks(szse_missing)
        key_force = False
    for chunk_start, chunk_end in chunks:
        if not key_force and not _claim_attempt(
            f"szse:{chunk_start}~{chunk_end}", force=False
        ):
            continue
        rows = etf_share_service.fetch_szse_range(chunk_start, chunk_end)
        if rows:
            etf_share_service._write_szse_rows(db, selected_group, rows)


# ── 净值同步 ──────────────────────────────────────────────────────────


def parse_nav_payload(payload: Any) -> list[tuple[str, float]]:
    if not isinstance(payload, dict):
        return []
    data = payload.get("Data")
    if not isinstance(data, dict):
        return []
    rows = data.get("LSJZList")
    if not isinstance(rows, list):
        return []
    parsed: list[tuple[str, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        day = str(row.get("FSRQ") or "").strip()[:10]
        nav = _float(row.get("DWJZ"))
        if len(day) == 10 and nav is not None and nav > 0:
            parsed.append((day, nav))
    return parsed


def fetch_fund_nav(code: str, page_index: int = 1) -> list[tuple[str, float]]:
    payload = market_get(
        _NAV_URL,
        host_key="api.fund.eastmoney.com",
        params={
            "fundCode": code,
            "pageIndex": page_index,
            "pageSize": _NAV_PAGE_SIZE,
        },
        headers=_NAV_HEADERS,
        parse="json",
        timeout=15,
        retries=1,
        total_timeout=30,
        min_interval_s=0.4,
        log_label=f"国家队ETF净值 {code}",
    )
    rows = parse_nav_payload(payload)
    if not rows:
        logger.warning("[国家队ETF] 基金净值 %s 第 %s 页返回为空", code, page_index)
    return rows


def sync_nav(
    db: Session,
    targets: list[str],
    *,
    force: bool = False,
    pool: list[dict[str, Any]] | None = None,
) -> None:
    """补齐目标窗口内各 ETF 的单位净值（东财单页 20 条，按已有天数逐页推进）。"""
    if not targets:
        return
    today = etf_share_service.today_cn().isoformat()
    now = _now_cn()
    codes = tuple(fund["code"] for fund in pool) if pool is not None else _pool_codes()
    start, end = targets[0], targets[-1]
    due = [
        day
        for day in targets
        if day < today or (day == today and now.hour >= _PUBLISH_HOUR)
    ]
    if not due:
        return
    existing_rows = (
        db.query(EtfNavSnapshot)
        .filter(
            EtfNavSnapshot.code.in_(codes),
            EtfNavSnapshot.trade_date >= start,
            EtfNavSnapshot.trade_date <= end,
        )
        .all()
    )
    existing = {(row.code, row.trade_date): row for row in existing_rows}
    changed = False
    for code in codes:
        code_days = [day for c, day in existing if c == code]
        missing = [day for day in due if (code, day) not in existing]
        if not missing and not force:
            continue
        page_index = min(
            max(
                1,
                (len(code_days) + _NAV_PAGE_SIZE - 1) // _NAV_PAGE_SIZE + 1,
            ),
            _NAV_MAX_PAGES,
        )
        if not _claim_attempt(f"nav:{code}:{page_index}", force=force):
            continue
        rows = fetch_fund_nav(code, page_index=page_index)
        if not rows:
            continue
        for day, nav in rows:
            if day < start or day > end:
                continue
            current = existing.get((code, day))
            if current is None:
                row = EtfNavSnapshot(trade_date=day, code=code, nav=nav)
                db.add(row)
                existing[(code, day)] = row
                changed = True
            elif force and abs(float(current.nav) - nav) > 1e-9:
                current.nav = nav
                changed = True
    if changed:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            logger.info("[国家队ETF] 净值写入存在并发，跳过本轮")


# ── 统计口径 ──────────────────────────────────────────────────────────


def _series_by_code(
    rows: Iterable[Any],
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for row in rows:
        out.setdefault(row.code, {})[row.trade_date] = float(row.shares_yi)
    return out


def _nav_lookup(
    nav_by_code: dict[str, dict[str, float]], code: str
) -> tuple[list[str], list[float]]:
    series = nav_by_code.get(code) or {}
    days = sorted(series)
    return days, [series[day] for day in days]


def _nav_at(days: list[str], values: list[float], day: str) -> float | None:
    if not days:
        return None
    idx = bisect_right(days, day) - 1
    if idx < 0:
        return None
    return values[idx]


def build_payload(db: Session, targets: list[str]) -> dict[str, Any]:
    """按交易日窗口构建监控池规模、净申购与分基金明细。"""
    pool = pool_funds()
    codes = [fund["code"] for fund in pool]
    today = etf_share_service.today_cn().isoformat()
    if not targets:
        return {
            "group": NATIONAL_TEAM_GROUP_ID,
            "group_label": "国家队 ETF",
            "scope": _SCOPE,
            "as_of": None,
            "dates": [],
            "metrics": [],
            "series": {},
            "funds": [],
            "categories": [
                {"id": key, "label": label}
                for key, label in CATEGORY_LABELS.items()
            ],
            "sources": _sources(None),
            "coverage": {"trading_days": 0, "target": 0, "complete": False},
        }
    start, end = targets[0], targets[-1]
    share_rows = (
        db.query(EtfShareSnapshot)
        .filter(
            EtfShareSnapshot.code.in_(codes),
            EtfShareSnapshot.trade_date >= start,
            EtfShareSnapshot.trade_date <= end,
        )
        .all()
    )
    nav_rows = (
        db.query(EtfNavSnapshot)
        .filter(
            EtfNavSnapshot.code.in_(codes),
            EtfNavSnapshot.trade_date >= start,
            EtfNavSnapshot.trade_date <= end,
        )
        .all()
    )
    shares = _series_by_code(share_rows)
    nav_by_code: dict[str, dict[str, float]] = {
        code: {} for code in codes
    }
    for row in nav_rows:
        nav_by_code.setdefault(row.code, {})[row.trade_date] = float(row.nav)
    nav_index = {code: _nav_lookup(nav_by_code, code) for code in codes}

    dates = [
        day
        for day in targets
        if any(day in shares.get(code, {}) for code in codes)
    ]
    if not dates:
        return {
            "group": NATIONAL_TEAM_GROUP_ID,
            "group_label": "国家队 ETF",
            "scope": _SCOPE,
            "as_of": None,
            "dates": [],
            "metrics": [],
            "series": {},
            "funds": [],
            "categories": [
                {"id": key, "label": label}
                for key, label in CATEGORY_LABELS.items()
            ],
            "sources": _sources(None),
            "coverage": {"trading_days": 0, "target": len(targets), "complete": False},
        }

    # 每只 ETF 的规模与每日净申购
    scale_by_code: dict[str, dict[str, float]] = {code: {} for code in codes}
    net_by_code: dict[str, dict[str, float]] = {code: {} for code in codes}
    fund_meta = {fund["code"]: fund for fund in pool}
    for code in codes:
        series = shares.get(code) or {}
        nav_days, nav_vals = nav_index[code]
        prev_shares: float | None = None
        for day in dates:
            value = series.get(day)
            if value is None:
                continue
            nav = _nav_at(nav_days, nav_vals, day)
            if nav is None:
                prev_shares = value
                continue
            scale_by_code[code][day] = value * nav
            if prev_shares is not None:
                net_by_code[code][day] = (value - prev_shares) * nav
            prev_shares = value

    def _sum_by_day(selected: list[str], table: dict[str, dict[str, float]], day: str) -> float | None:
        if not selected:
            return None
        values = [table.get(code, {}).get(day) for code in selected]
        if any(value is None for value in values):
            # 任一成分缺数据时不展示残缺合计，避免曲线出现虚假的骤降/骤升
            return None
        return round(sum(values), 4)

    scale_total: list[float | None] = []
    scale_categories: dict[str, list[float | None]] = {
        key: [] for key in CATEGORY_LABELS
    }
    net_daily: list[float | None] = []
    for idx, day in enumerate(dates):
        total = _sum_by_day(codes, scale_by_code, day)
        scale_total.append(total)
        for key in CATEGORY_LABELS:
            members = [
                code for code in codes if fund_meta[code]["category"] == key
            ]
            scale_categories[key].append(_sum_by_day(members, scale_by_code, day))
        if idx == 0:
            net_daily.append(None)
            continue
        net_values = [net_by_code.get(code, {}).get(day) for code in codes]
        if any(value is None for value in net_values):
            net_daily.append(None)
        else:
            net_daily.append(round(sum(net_values), 4))

    cumulative: list[float | None] = []
    running = 0.0
    started = False
    for idx, value in enumerate(net_daily):
        if idx == 0:
            started = scale_total[0] is not None
            cumulative.append(0.0 if started else None)
            continue
        if value is not None:
            running += value
            started = True
        cumulative.append(round(running, 4) if started else None)

    funds: list[dict[str, Any]] = []
    for fund in pool:
        code = fund["code"]
        series = shares.get(code) or {}
        present_days = [day for day in dates if day in series]
        if not present_days:
            continue
        latest_day = present_days[-1]
        latest = series[latest_day]
        previous = series[present_days[-2]] if len(present_days) > 1 else None
        delta = round(latest - previous, 6) if previous is not None else None
        delta_pct = (
            round((latest - previous) / previous * 100, 4)
            if previous not in (None, 0)
            else None
        )
        nav_days, nav_vals = nav_index[code]
        nav = _nav_at(nav_days, nav_vals, latest_day)
        scale = round(latest * nav, 4) if nav is not None else None
        net_buy = round(delta * nav, 4) if delta is not None and nav is not None else None
        net_series = net_by_code.get(code, {})
        net_5d = round(
            sum(
                net_series[day]
                for day in dates[-5:]
                if net_series.get(day) is not None
            ),
            4,
        )
        net_20d = round(
            sum(
                net_series[day]
                for day in dates[-20:]
                if net_series.get(day) is not None
            ),
            4,
        )
        funds.append(
            {
                "code": code,
                "name": fund["name"],
                "category": fund["category"],
                "category_label": fund["category_label"],
                "latest": round(latest, 6),
                "latest_date": latest_day,
                "delta": delta,
                "delta_pct": delta_pct,
                "nav": round(nav, 4) if nav is not None else None,
                "scale_yi": scale,
                "net_buy_yi": net_buy,
                "net_buy_5d_yi": net_5d,
                "net_buy_20d_yi": net_20d,
                "values": [
                    round(series[day], 6) if day in series else None
                    for day in dates
                ],
            }
        )

    metrics = _build_metrics(
        dates, scale_total, net_daily, cumulative
    )

    required = [day for day in targets if day != today]
    covered = {
        day
        for day in required
        if all(
            day in shares.get(code, {}) and day in nav_by_code.get(code, {})
            for code in codes
        )
    }
    complete = all(day in covered for day in required) if required else bool(targets)
    as_of = dates[-1] if dates else None

    series_payload: dict[str, list[float | None]] = {
        "scale_total": scale_total,
        "net_buy_daily": net_daily,
        "net_buy_cumulative": cumulative,
    }
    for key, values in scale_categories.items():
        series_payload[f"scale_{key}"] = values

    return {
        "group": NATIONAL_TEAM_GROUP_ID,
        "group_label": "国家队 ETF",
        "scope": _SCOPE,
        "as_of": as_of,
        "dates": dates,
        "metrics": metrics,
        "series": series_payload,
        "funds": funds,
        "categories": [
            {"id": key, "label": label}
            for key, label in CATEGORY_LABELS.items()
        ],
        "sources": _sources(as_of),
        "coverage": {
            "trading_days": len(covered),
            "target": len(targets),
            "complete": complete,
        },
    }


_SCOPE = (
    "跟踪中央汇金等国家队重仓的 11 只宽基 ETF：盘中实时监控放量/溢价异动并推送，"
    "盘后用交易所份额变化 × 单位净值估算净申购与监控池总规模（代理指标，非实际账户持仓）。"
)


def _sources(as_of: str | None) -> list[dict[str, Any]]:
    return [
        {
            "id": "sse_etf_share",
            "name": "上海证券交易所 · ETF 基金规模",
            "url": "https://www.sse.com.cn/",
            "cadence": "日度（盘后）",
            "start": None,
            "latest": as_of,
        },
        {
            "id": "szse_etf_share",
            "name": "深圳证券交易所 · ETF 基金规模",
            "url": "https://www.szse.cn/market/fund/volume/etf/index.html",
            "cadence": "日度（盘后）",
            "start": None,
            "latest": as_of,
        },
        {
            "id": "eastmoney_fund_nav",
            "name": "东方财富 · 基金单位净值",
            "url": "https://fundf10.eastmoney.com/",
            "cadence": "日度",
            "start": None,
            "latest": as_of,
        },
        {
            "id": "tencent_quote",
            "name": "腾讯财经 · 实时行情（含 IOPV）",
            "url": "https://gu.qq.com/",
            "cadence": "实时",
            "start": None,
            "latest": as_of,
        },
    ]


def _finite(values: list[float | None]) -> list[tuple[int, float]]:
    return [
        (idx, value)
        for idx, value in enumerate(values)
        if isinstance(value, (int, float)) and value == value
    ]


def _metric(
    metric_id: str,
    label: str,
    dates: list[str],
    values: list[float | None],
    *,
    latest: float | None,
    prior: float | None,
) -> dict[str, Any]:
    delta = (
        round(latest - prior, 4)
        if latest is not None and prior is not None
        else None
    )
    delta_pct = (
        round(delta / abs(prior) * 100, 2)
        if delta is not None and prior not in (None, 0)
        else None
    )
    latest_date = None
    if latest is not None:
        for idx in range(len(values) - 1, -1, -1):
            value = values[idx]
            if isinstance(value, (int, float)) and value == value:
                latest_date = dates[idx] if idx < len(dates) else None
                break
    return {
        "id": metric_id,
        "label": label,
        "unit": "亿元",
        "latest": round(latest, 4) if latest is not None else None,
        "latest_date": latest_date,
        "delta": delta,
        "delta_pct": delta_pct,
    }


def _build_metrics(
    dates: list[str],
    scale_total: list[float | None],
    net_daily: list[float | None],
    cumulative: list[float | None],
) -> list[dict[str, Any]]:
    finite_net = _finite(net_daily)
    scale_points = _finite(scale_total)
    scale_latest = scale_points[-1][1] if scale_points else None
    scale_prior = scale_points[-2][1] if len(scale_points) > 1 else None
    net_latest = finite_net[-1][1] if finite_net else None
    net_prior = finite_net[-2][1] if len(finite_net) > 1 else None

    def _sum_last(values: list[float | None], count: int) -> float | None:
        recent = [
            value
            for value in values[-count:]
            if isinstance(value, (int, float)) and value == value
        ]
        return round(sum(recent), 4) if recent else None

    net_5d = _sum_last(net_daily, 5)
    net_5d_prior = (
        round(sum(v for _, v in finite_net[-10:-5]), 4)
        if len(finite_net) > 5
        else None
    )
    net_20d = _sum_last(net_daily, 20)
    net_20d_prior = (
        round(sum(v for _, v in finite_net[-40:-20]), 4)
        if len(finite_net) > 20
        else None
    )
    cumulative_latest = cumulative[-1] if cumulative else None
    return [
        _metric(
            "scale_total",
            "监控池总规模",
            dates,
            scale_total,
            latest=scale_latest,
            prior=scale_prior,
        ),
        _metric(
            "net_buy_daily",
            "当日估算净申购",
            dates,
            net_daily,
            latest=net_latest,
            prior=net_prior,
        ),
        _metric(
            "net_buy_5d",
            "近5日净申购",
            dates,
            net_daily,
            latest=net_5d,
            prior=net_5d_prior,
        ),
        _metric(
            "net_buy_20d",
            "近20日净申购",
            dates,
            net_daily,
            latest=net_20d,
            prior=net_20d_prior,
        ),
        _metric(
            "net_buy_window",
            f"近{len(dates)}日累计净申购",
            dates,
            cumulative,
            latest=cumulative_latest,
            prior=None,
        ),
    ]


def get_curve_payload(
    db: Session,
    group_id: str = NATIONAL_TEAM_GROUP_ID,
    days: int = 90,
    *,
    force: bool = False,
    network: bool = True,
) -> dict[str, Any]:
    if group_id != NATIONAL_TEAM_GROUP_ID:
        raise ValueError(f"unknown national team group: {group_id}")
    targets = etf_share_service.target_trade_dates(days)
    if network:
        sync_shares(db, targets, force=force)
        sync_nav(db, targets, force=force)
    return build_payload(db, targets)


# ── 实时行情与异动 ────────────────────────────────────────────────────


def _tencent_symbol(code: str) -> str:
    return ("sh" if code.startswith(("5", "6", "9")) else "sz") + code


def parse_quote_line(line: str) -> dict[str, Any] | None:
    head, _, value = line.strip().partition("=")
    if not head.startswith("v_"):
        return None
    parts = value.strip().strip('";').split("~")
    if len(parts) < 36:
        return None
    code = str(parts[2] or "").strip()
    price = _float(parts[3])
    if not code or price is None or price <= 0:
        return None
    turnover = 0.0
    if "/" in str(parts[35]):
        segments = str(parts[35]).split("/")
        if len(segments) >= 3:
            turnover = _float(segments[2]) or 0.0
    if turnover <= 0 and len(parts) > 37:
        wan = _float(parts[37])
        if wan:
            turnover = wan * 10000
    iopv = _float(parts[78]) if len(parts) > 78 else None
    nav = _float(parts[81]) if len(parts) > 81 else None
    premium_pct = (
        round((price - iopv) / iopv * 100, 3)
        if iopv is not None and iopv > 0
        else None
    )
    return {
        "code": code,
        "name": str(parts[1] or "").strip(),
        "price": round(price, 4),
        "prev_close": _float(parts[4]),
        "open": _float(parts[5]),
        "high": _float(parts[33]),
        "low": _float(parts[34]),
        "volume": _float(parts[6]),
        "turnover": round(turnover, 2),
        "turnover_yi": round(turnover / 100_000_000, 3),
        "turnover_rate": _float(parts[38]) if len(parts) > 38 else None,
        "volume_ratio": _float(parts[49]) if len(parts) > 49 else None,
        "change_pct": _float(parts[32]),
        "change_amount": _float(parts[31]),
        "iopv": iopv,
        "nav": nav,
        "premium_pct": premium_pct,
        "quote_time": _parse_quote_time(str(parts[30] or "")),
        "source": "tencent",
    }


def _parse_quote_time(raw: str) -> str:
    text = raw.strip()
    if len(text) >= 14 and text[:14].isdigit():
        return (
            f"{text[0:4]}-{text[4:6]}-{text[6:8]}T"
            f"{text[8:10]}:{text[10:12]}:{text[12:14]}"
        )
    return text


def fetch_etf_quotes(codes: Iterable[str]) -> dict[str, dict[str, Any]]:
    code_list = list(codes)
    if not code_list:
        return {}
    query = ",".join(_tencent_symbol(code) for code in code_list)
    text = market_get(
        f"{_QUOTE_URL}{query}",
        host_key="qt.gtimg.cn",
        headers=_QUOTE_HEADERS,
        parse="text",
        encoding="gbk",
        timeout=8.0,
        retries=1,
        total_timeout=16.0,
        force_ipv4=True,
        log_label="国家队ETF实时行情",
    )
    if not isinstance(text, str):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for line in text.split(";"):
        quote = parse_quote_line(line)
        if quote is not None:
            out[quote["code"]] = quote
    return out


def evaluate_quote(
    quote: dict[str, Any], config: dict[str, Any]
) -> tuple[str | None, list[str]]:
    """命中量比/溢价异动时返回 (kind, reasons)。"""
    reasons: list[str] = []
    turnover = float(quote.get("turnover_yi") or 0.0)
    min_turnover = float(config.get("min_turnover_yi") or 0.0)
    volume_ratio = _float(quote.get("volume_ratio"))
    premium = _float(quote.get("premium_pct"))
    if (
        turnover >= min_turnover
        and volume_ratio is not None
        and volume_ratio >= float(config["volume_ratio_threshold"])
    ):
        reasons.append("volume")
    if (
        turnover >= min_turnover
        and premium is not None
        and abs(premium) >= float(config["premium_threshold_pct"])
    ):
        reasons.append("premium")
    if not reasons:
        return None, []
    return "+".join(reasons), reasons


def _format_intraday_message(
    quote: dict[str, Any], reasons: list[str]
) -> str:
    name = quote.get("name") or quote.get("code")
    pieces: list[str] = []
    if "volume" in reasons and quote.get("volume_ratio") is not None:
        pieces.append(f"量比 {quote['volume_ratio']:.2f}")
    pieces.append(f"成交额 {float(quote.get('turnover_yi') or 0):.1f}亿")
    if quote.get("premium_pct") is not None:
        pieces.append(f"溢价 {quote['premium_pct']:+.2f}%")
    if quote.get("price") is not None:
        change = quote.get("change_pct")
        change_text = f" ({change:+.2f}%)" if change is not None else ""
        pieces.append(f"现价 {quote['price']:.3f}{change_text}")
    return f"{name}({quote['code']}) " + " · ".join(pieces)


def _recent_alerts(
    db: Session, limit: int = 30, *, codes: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    query = db.query(NationalTeamAlert)
    if codes is not None:
        code_list = list(codes)
        query = query.filter(
            or_(
                NationalTeamAlert.code.in_(code_list),
                NationalTeamAlert.code == "POOL",
            )
        )
    rows = (
        query.order_by(NationalTeamAlert.triggered_at.desc(), NationalTeamAlert.id.desc())
        .limit(limit)
        .all()
    )
    out: list[dict[str, Any]] = []
    for row in rows:
        triggered = row.triggered_at
        if triggered.tzinfo is None:
            triggered = triggered.replace(tzinfo=timezone.utc)
        out.append(
            {
                "id": row.id,
                "alert_date": row.alert_date,
                "triggered_at": triggered.astimezone(_CN_TZ).strftime(
                    "%Y-%m-%d %H:%M:%S"
                ),
                "code": row.code,
                "name": row.name or row.code,
                "kind": row.kind,
                "message": row.message,
                "notified": bool(row.notified),
                "notify_error": row.notify_error or "",
            }
        )
    return out


def _latest_snapshot_map(db: Session, codes: list[str]) -> dict[str, dict[str, Any]]:
    targets = etf_share_service.target_trade_dates(10)
    if not targets:
        return {}
    start, end = targets[0], targets[-1]
    share_rows = (
        db.query(EtfShareSnapshot)
        .filter(
            EtfShareSnapshot.code.in_(codes),
            EtfShareSnapshot.trade_date >= start,
            EtfShareSnapshot.trade_date <= end,
        )
        .all()
    )
    nav_rows = (
        db.query(EtfNavSnapshot)
        .filter(
            EtfNavSnapshot.code.in_(codes),
            EtfNavSnapshot.trade_date >= start,
            EtfNavSnapshot.trade_date <= end,
        )
        .all()
    )
    shares: dict[str, list[tuple[str, float]]] = {}
    for row in share_rows:
        shares.setdefault(row.code, []).append((row.trade_date, float(row.shares_yi)))
    nav_by_code: dict[str, dict[str, float]] = {}
    for row in nav_rows:
        nav_by_code.setdefault(row.code, {})[row.trade_date] = float(row.nav)
    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        entries = sorted(shares.get(code) or [])
        if not entries:
            continue
        day, value = entries[-1]
        previous = entries[-2][1] if len(entries) > 1 else None
        nav_days, nav_vals = _nav_lookup(nav_by_code, code)
        nav = _nav_at(nav_days, nav_vals, day)
        out[code] = {
            "shares_yi": round(value, 4),
            "latest_date": day,
            "delta": round(value - previous, 4) if previous is not None else None,
            "nav": round(nav, 4) if nav is not None else None,
            "scale_yi": round(value * nav, 2) if nav is not None else None,
        }
    return out


def live_payload(db: Session, *, now: datetime | None = None) -> dict[str, Any]:
    now_cn = now.astimezone(_CN_TZ) if now else _now_cn()
    pool = pool_funds()
    codes = [fund["code"] for fund in pool]
    try:
        quotes = fetch_etf_quotes(codes)
    except Exception:
        logger.exception("[国家队ETF] 实时行情抓取失败")
        quotes = {}
    snapshot = _latest_snapshot_map(db, codes)
    config = load_config(db)
    funds: list[dict[str, Any]] = []
    for fund in pool:
        quote = quotes.get(fund["code"]) or {}
        meta = snapshot.get(fund["code"]) or {}
        anomaly, reasons = (
            evaluate_quote(quote, config) if quote else (None, [])
        )
        funds.append(
            {
                "code": fund["code"],
                "name": fund["name"],
                "category": fund["category"],
                "category_label": fund["category_label"],
                "price": quote.get("price"),
                "change_pct": quote.get("change_pct"),
                "high": quote.get("high"),
                "low": quote.get("low"),
                "volume_ratio": quote.get("volume_ratio"),
                "turnover_yi": quote.get("turnover_yi"),
                "turnover_rate": quote.get("turnover_rate"),
                "iopv": quote.get("iopv"),
                "premium_pct": quote.get("premium_pct"),
                "quote_time": quote.get("quote_time"),
                "anomaly": anomaly,
                "reasons": reasons,
                "shares_yi": meta.get("shares_yi"),
                "shares_delta_yi": meta.get("delta"),
                "nav": meta.get("nav"),
                "scale_yi": meta.get("scale_yi"),
                "shares_date": meta.get("latest_date"),
            }
        )
    return {
        "as_of": now_cn.isoformat(),
        "market_status": market_status("CN", now_cn),
        "is_trading_day": is_trading_day("CN", now_cn.date()),
        "funds": funds,
        "alerts": _recent_alerts(db, codes=codes),
        "config": config,
    }


# ── 通知发送 ──────────────────────────────────────────────────────────


def _channel_configs(db: Session) -> list[tuple[str, dict[str, Any]]]:
    rows = (
        db.query(NotifyChannel)
        .filter(
            NotifyChannel.enabled.is_(True),
            NotifyChannel.is_default.is_(True),
        )
        .all()
    )
    if not rows:
        rows = db.query(NotifyChannel).filter(NotifyChannel.enabled.is_(True)).all()
    return [(row.type, row.config or {}) for row in rows]


async def _deliver(
    channels: list[tuple[str, dict[str, Any]]],
    title: str,
    content: str,
) -> dict[str, Any]:
    if not channels:
        return {"success": False, "error": "没有可用的通知渠道", "channels": 0}
    manager = NotifierManager()
    for channel_type, config in channels:
        manager.add_channel(channel_type, config)
    result = await manager.notify_with_result(title, content)
    result["channels"] = len(channels)
    return result


def _utc_naive(now_cn: datetime) -> datetime:
    return now_cn.astimezone(timezone.utc).replace(tzinfo=None)


async def scan_intraday_once(
    *, now: datetime | None = None, dry_run: bool = False
) -> dict[str, Any]:
    now_cn = now.astimezone(_CN_TZ) if now else _now_cn()
    db = SessionLocal()
    try:
        config = load_config(db)
        if not config.get("enabled"):
            return {"triggered": 0, "skipped": "disabled"}
        if not config.get("intraday_alerts"):
            return {"triggered": 0, "skipped": "intraday_disabled"}
        status = market_status("CN", now_cn)
        if status != "trading":
            return {"triggered": 0, "skipped": f"market_{status}"}
        pool = pool_funds()
        quotes = await asyncio.to_thread(fetch_etf_quotes, [f["code"] for f in pool])
        if not quotes:
            return {"triggered": 0, "skipped": "no_quotes"}
        fund_by_code = {fund["code"]: fund for fund in pool}
        utc_now = _utc_naive(now_cn)
        cooldown = int(config["cooldown_minutes"])
        since = utc_now - timedelta(minutes=cooldown)
        created: list[dict[str, Any]] = []
        for code, quote in quotes.items():
            fund = fund_by_code.get(code)
            if fund is None:
                continue
            quote = dict(quote)
            quote["name"] = fund["name"] or quote.get("name")
            kind, reasons = evaluate_quote(quote, config)
            if not kind:
                continue
            duplicate = (
                db.query(NationalTeamAlert.id)
                .filter(
                    NationalTeamAlert.code == code,
                    NationalTeamAlert.kind == kind,
                    NationalTeamAlert.triggered_at >= since,
                )
                .first()
            )
            if duplicate is not None:
                continue
            message = _format_intraday_message(quote, reasons)
            detail = {
                "price": quote.get("price"),
                "change_pct": quote.get("change_pct"),
                "volume_ratio": quote.get("volume_ratio"),
                "turnover_yi": quote.get("turnover_yi"),
                "premium_pct": quote.get("premium_pct"),
                "quote_time": quote.get("quote_time"),
                "reasons": reasons,
            }
            if dry_run:
                created.append(
                    {
                        "code": code,
                        "name": fund["name"],
                        "kind": kind,
                        "message": message,
                    }
                )
                continue
            alert = NationalTeamAlert(
                alert_date=now_cn.date().isoformat(),
                triggered_at=utc_now,
                code=code,
                name=fund["name"],
                kind=kind,
                message=message,
                detail=detail,
                notified=False,
            )
            db.add(alert)
            db.flush()
            created.append(
                {
                    "id": alert.id,
                    "code": code,
                    "name": fund["name"],
                    "kind": kind,
                    "message": message,
                }
            )
        if not created or dry_run:
            if not dry_run:
                db.commit()
            return {"triggered": len(created), "items": created}
        db.commit()
        channels = _channel_configs(db)
        if len(created) == 1:
            first = created[0]
            title = f"【国家队ETF异动】{first['name']} {first['code']}"
        else:
            title = f"【国家队ETF异动】{len(created)} 只宽基 ETF 出现异动"
        lines = [f"- {item['message']}" for item in created]
        lines.append(
            "时间："
            + now_cn.strftime("%H:%M")
            + " · 口径：量比/成交额/IOPV 溢价异动，仅作疑似国家队申购或护盘的线索。"
        )
        result = await _deliver(channels, title, "\n".join(lines))
        for item in created:
            row = db.get(NationalTeamAlert, item["id"])
            if row is not None:
                row.notified = bool(result.get("success"))
                row.notify_error = str(result.get("error") or "")[:256]
        db.commit()
        return {
            "triggered": len(created),
            "items": created,
            "notify": result,
        }
    finally:
        db.close()


async def post_close_digest_once(*, now: datetime | None = None) -> dict[str, Any]:
    now_cn = now.astimezone(_CN_TZ) if now else _now_cn()
    today = now_cn.date().isoformat()
    if not is_trading_day("CN", now_cn.date()):
        return {"skipped": "non_trading_day"}
    if now_cn.hour < _DIGEST_HOUR:
        return {"skipped": "too_early"}
    db = SessionLocal()
    try:
        config = load_config(db)
        if not config.get("enabled"):
            return {"skipped": "disabled"}
        if not config.get("post_close_alerts"):
            return {"skipped": "post_close_disabled"}
        if _get_setting(db, _DAILY_DIGEST_KEY) == today:
            return {"skipped": "already_checked"}
        targets = etf_share_service.target_trade_dates(5)
        await asyncio.to_thread(sync_shares, db, targets, force=False)
        await asyncio.to_thread(sync_nav, db, targets, force=False)
        payload = build_payload(db, targets)
        dates = payload.get("dates") or []
        if not dates or dates[-1] != today:
            return {"skipped": "not_published"}
        pool_size = len(pool_funds())
        funds = [fund for fund in payload["funds"] if fund.get("latest_date") == today]
        if len(funds) < pool_size:
            return {"skipped": "partial"}
        net_daily = payload["series"].get("net_buy_daily") or []
        latest_net = net_daily[-1] if net_daily else None
        if latest_net is None:
            return {"skipped": "no_data"}
        threshold = float(config["daily_net_buy_threshold_yi"])
        max_fund = max(
            (abs(fund["net_buy_yi"]) for fund in funds if fund.get("net_buy_yi") is not None),
            default=0.0,
        )
        if abs(latest_net) < threshold and max_fund < threshold:
            _set_setting(db, _DAILY_DIGEST_KEY, today, "最近一次国家队 ETF 盘后检查日期")
            db.commit()
            return {"skipped": "below_threshold", "net_buy_yi": latest_net}
        scale_series = payload["series"].get("scale_total") or []
        scale_latest = next(
            (value for value in reversed(scale_series) if value is not None), None
        )
        top = sorted(
            (fund for fund in funds if fund.get("net_buy_yi") is not None),
            key=lambda fund: abs(fund["net_buy_yi"]),
            reverse=True,
        )[:4]
        lines = [
            f"监控池估算净申购 {latest_net:+.1f} 亿元 · 监控池总规模 {scale_latest:.0f} 亿元"
            if scale_latest is not None
            else f"监控池估算净申购 {latest_net:+.1f} 亿元",
            "主要变动：",
        ]
        for fund in top:
            lines.append(
                f"- {fund['name']}({fund['code']}) 净申购 {fund['net_buy_yi']:+.1f} 亿元"
                f"（份额 {fund.get('delta') or 0:+.1f} 亿份）"
            )
        lines.append("口径：交易所盘后份额变化 × 单位净值估算，非实际账户持仓。")
        title = f"【国家队ETF】盘后份额变动 {today}"
        content = "\n".join(lines)
        utc_now = _utc_naive(now_cn)
        if _get_setting(db, _DAILY_DIGEST_KEY) != today:
            alert = NationalTeamAlert(
                alert_date=today,
                triggered_at=utc_now,
                code="POOL",
                name="国家队ETF池",
                kind="daily_share",
                message=content.replace("\n", " "),
                detail={
                    "net_buy_yi": latest_net,
                    "scale_yi": scale_latest,
                    "top": [
                        {
                            "code": fund["code"],
                            "name": fund["name"],
                            "net_buy_yi": fund["net_buy_yi"],
                        }
                        for fund in top
                    ],
                },
                notified=False,
            )
            db.add(alert)
            db.flush()
            alert_id = alert.id
            db.commit()
            channels = _channel_configs(db)
            result = await _deliver(channels, title, content)
            row = db.get(NationalTeamAlert, alert_id)
            if row is not None:
                row.notified = bool(result.get("success"))
                row.notify_error = str(result.get("error") or "")[:256]
            _set_setting(db, _DAILY_DIGEST_KEY, today, "最近一次国家队 ETF 盘后检查日期")
            db.commit()
            return {
                "triggered": True,
                "net_buy_yi": latest_net,
                "notify": result,
            }
        return {"skipped": "already_checked"}
    finally:
        db.close()


async def send_test_notification(db: Session) -> dict[str, Any]:
    channels = _channel_configs(db)
    config = load_config(db)
    targets = etf_share_service.target_trade_dates(5)
    payload = build_payload(db, targets)
    funds = [f for f in payload["funds"] if f.get("latest_date") == payload.get("as_of")]
    net_daily = payload["series"].get("net_buy_daily") or []
    latest_net = net_daily[-1] if net_daily else None
    scale_series = payload["series"].get("scale_total") or []
    scale_latest = next(
        (value for value in reversed(scale_series) if value is not None), None
    )
    lines = ["国家队 ETF 监控通知测试"]
    if latest_net is not None:
        lines.append(f"最新估算净申购：{latest_net:+.1f} 亿元")
    if scale_latest is not None:
        lines.append(f"监控池总规模：{scale_latest:.0f} 亿元")
    if funds:
        top = sorted(
            (f for f in funds if f.get("net_buy_yi") is not None),
            key=lambda f: abs(f["net_buy_yi"]),
            reverse=True,
        )[:3]
        for fund in top:
            lines.append(
                f"- {fund['name']}({fund['code']}) 净申购 {fund['net_buy_yi']:+.1f} 亿元"
            )
    lines.append(
        f"阈值：量比≥{config['volume_ratio_threshold']} 或 溢价≥±{config['premium_threshold_pct']}%，"
        f"成交额≥{config['min_turnover_yi']}亿；盘后净申购≥±{config['daily_net_buy_threshold_yi']}亿"
    )
    result = await _deliver(channels, "【国家队ETF】通知测试", "\n".join(lines))
    return result
