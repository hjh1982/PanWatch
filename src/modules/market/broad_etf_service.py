"""国家队监测：统一 15 只池的盘中放量、实时异动与盘后份额视图。"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import distinct, func
from sqlalchemy.orm import Session

from src.modules.market import (
    etf_share_service,
    intraday_flow_service,
    national_team_service as nt,
)
from src.modules.market.broad_etf_universe import (
    BROAD_CODES,
    BROAD_ETF_GROUP_ID,
    CORE_FUND_CODES,
    CATEGORY_LABELS,
    categories_for,
    pool_dicts,
)
from src.platform.persistence.database import SessionLocal
from src.platform.persistence.models import (
    EtfNavSnapshot,
    EtfShareSnapshot,
    NationalTeamAlert,
)
from src.platform.scheduling.trading_calendar import is_trading_day, market_status

logger = logging.getLogger(__name__)

GROUP_ID = BROAD_ETF_GROUP_ID
_CN_TZ = nt._CN_TZ
_SYNC_RETRY_S = 300.0
_SYNC_LOCK = threading.Lock()
_SYNC_RUNNING = False
_SYNC_LAST_ATTEMPT = 0.0
_SYNC_STATE: dict[str, Any] = {
    "running": False,
    "state": "idle",
    "started_at": None,
    "finished_at": None,
    "error": "",
}

# 供单元测试替换的薄别名
load_config = nt.load_config
save_config = nt.save_config
normalize_config = nt.normalize_config
validate_config_update = nt.validate_config_update
fetch_etf_quotes = nt.fetch_etf_quotes
evaluate_quote = nt.evaluate_quote
_format_intraday_message = nt._format_intraday_message
_recent_alerts = nt._recent_alerts
_latest_snapshot_map = nt._latest_snapshot_map
_nav_at = nt._nav_at
_nav_lookup = nt._nav_lookup
_series_by_code = nt._series_by_code
_sources = nt._sources
_build_metrics = nt._build_metrics
sync_shares = nt.sync_shares
sync_nav = nt.sync_nav


def _channel_configs(db: Session) -> list[tuple[str, dict[str, Any]]]:
    return nt._channel_configs(db)


async def _deliver(
    channels: list[tuple[str, dict[str, Any]]], title: str, content: str
) -> dict[str, Any]:
    return await nt._deliver(channels, title, content)


def _sync_state_copy() -> dict[str, Any]:
    with _SYNC_LOCK:
        return dict(_SYNC_STATE)


def _now_cn() -> datetime:
    return nt._now_cn()


def _round(value: float | None, digits: int = 4) -> float | None:
    return round(value, digits) if value is not None else None


# ── 盘后份额汇总 ──────────────────────────────────────────────────────


def _metric_labels(metrics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in metrics:
        copy = dict(item)
        if copy.get("id") == "scale_total":
            copy["label"] = "池内 ETF 总规模"
        elif copy.get("id") == "net_buy_daily":
            copy["label"] = "当日估算净申购"
        out.append(copy)
    return out


def _empty_fund(fund: dict[str, Any], dates: list[str]) -> dict[str, Any]:
    return {
        "code": fund["code"],
        "name": fund["name"],
        "category": fund["category"],
        "category_label": fund["category_label"],
        "is_core": fund["is_core"],
        "latest": None,
        "latest_date": None,
        "delta": None,
        "delta_pct": None,
        "nav": None,
        "scale_yi": None,
        "net_buy_yi": None,
        "net_buy_5d_yi": None,
        "net_buy_20d_yi": None,
        "values": [None] * len(dates),
    }


def build_scope_payload(
    db: Session, targets: list[str], funds: list[dict[str, Any]]
) -> dict[str, Any]:
    """按给定池构建盘后份额、规模与净申购；缺数据的基金不补零。"""
    codes = [fund["code"] for fund in funds]
    categories = categories_for(codes)
    if not targets or not codes:
        dates: list[str] = []
        series_payload: dict[str, list[float | None]] = {
            "scale_total": [],
            "net_buy_daily": [],
            "net_buy_cumulative": [],
            "valid_fund_count": [],
        }
        for item in categories:
            series_payload[f"scale_{item['id']}"] = []
        return {
            "fund_count": len(funds),
            "valid_fund_count": 0,
            "missing_codes": list(codes),
            "as_of": None,
            "dates": dates,
            "metrics": _metric_labels(_build_metrics([], [], [], [])),
            "series": series_payload,
            "funds": [_empty_fund(fund, dates) for fund in funds],
            "categories": categories,
            "coverage": {
                "trading_days": 0,
                "target": len(targets),
                "complete": False,
            },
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
    nav_by_code: dict[str, dict[str, float]] = {code: {} for code in codes}
    for row in nav_rows:
        nav_by_code.setdefault(row.code, {})[row.trade_date] = float(row.nav)
    nav_index = {code: _nav_lookup(nav_by_code, code) for code in codes}

    dates = [day for day in targets if any(day in shares.get(code, {}) for code in codes)]
    if not dates:
        empty = build_scope_payload(db, [], funds)
        empty["coverage"]["target"] = len(targets)
        return empty

    scale_by_code: dict[str, dict[str, float]] = {code: {} for code in codes}
    net_by_code: dict[str, dict[str, float]] = {code: {} for code in codes}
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

    scale_total: list[float | None] = []
    net_daily: list[float | None] = []
    valid_counts: list[int] = []
    scale_categories: dict[str, list[float | None]] = {
        item["id"]: [] for item in categories
    }
    for idx, day in enumerate(dates):
        valid_scale = [
            scale_by_code[code][day] for code in codes if day in scale_by_code[code]
        ]
        valid_counts.append(len(valid_scale))
        scale_total.append(round(sum(valid_scale), 4) if valid_scale else None)
        for item in categories:
            cat = item["id"]
            cat_codes = [fund["code"] for fund in funds if fund["category"] == cat]
            vals = [
                scale_by_code[code][day]
                for code in cat_codes
                if day in scale_by_code[code]
            ]
            scale_categories[cat].append(round(sum(vals), 4) if vals else None)
        if idx == 0:
            net_daily.append(None)
        else:
            net_vals = [
                net_by_code[code][day]
                for code in codes
                if day in net_by_code[code]
            ]
            net_daily.append(round(sum(net_vals), 4) if net_vals else None)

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

    out_funds: list[dict[str, Any]] = []
    for fund in funds:
        code = fund["code"]
        series = shares.get(code) or {}
        present_days = [day for day in dates if day in series]
        if not present_days:
            out_funds.append(_empty_fund(fund, dates))
            continue
        latest_day = present_days[-1]
        latest = series[latest_day]
        previous = series[present_days[-2]] if len(present_days) > 1 else None
        delta = _round(latest - previous, 6) if previous is not None else None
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
            sum(net_series[day] for day in dates[-5:] if day in net_series), 4
        )
        net_20d = round(
            sum(net_series[day] for day in dates[-20:] if day in net_series), 4
        )
        out_funds.append(
            {
                "code": code,
                "name": fund["name"],
                "category": fund["category"],
                "category_label": fund["category_label"],
                "is_core": fund["is_core"],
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

    as_of = dates[-1]
    latest_scale_codes = [
        code for code in codes if as_of in scale_by_code.get(code, {})
    ]
    missing_codes = [code for code in codes if code not in latest_scale_codes]
    valid_fund_count = len(latest_scale_codes)
    metrics = _metric_labels(_build_metrics(dates, scale_total, net_daily, cumulative))
    series_payload = {
        "scale_total": scale_total,
        "net_buy_daily": net_daily,
        "net_buy_cumulative": cumulative,
        "valid_fund_count": valid_counts,
    }
    for key, values in scale_categories.items():
        series_payload[f"scale_{key}"] = values

    covered_days = sum(
        1
        for idx in range(len(dates))
        if valid_counts[idx] == len(codes)
    )
    return {
        "fund_count": len(funds),
        "valid_fund_count": valid_fund_count,
        "missing_codes": missing_codes,
        "as_of": as_of,
        "dates": dates,
        "metrics": metrics,
        "series": series_payload,
        "funds": out_funds,
        "categories": categories,
        "coverage": {
            "trading_days": covered_days,
            "target": len(targets),
            "complete": not missing_codes,
        },
    }


def _post_close_for_targets(db: Session, targets: list[str]) -> dict[str, Any]:
    all_scope = build_scope_payload(db, targets, pool_dicts())
    core_scope = build_scope_payload(db, targets, pool_dicts(core_only=True))
    as_of = all_scope.get("as_of") or core_scope.get("as_of")
    dates = all_scope.get("dates") or core_scope.get("dates") or []
    return {
        "as_of": as_of,
        "dates": dates,
        "sources": _sources(as_of),
        "scopes": {"all": all_scope, "core": core_scope},
    }


def post_close_payload(db: Session, days: int = 90) -> dict[str, Any]:
    targets = etf_share_service.target_trade_dates(days)
    return _post_close_for_targets(db, targets)


def _sync_share_data(db: Session, targets: list[str], *, force: bool) -> None:
    pool = pool_dicts()
    group = etf_share_service._GROUP_BY_ID[BROAD_ETF_GROUP_ID]
    sync_shares(db, targets, force=force, pool=pool, group=group)
    sync_nav(db, targets, force=force, pool=pool)


def _sync_worker(targets: tuple[str, ...], force: bool) -> None:
    global _SYNC_RUNNING
    db = SessionLocal()
    error = ""
    try:
        _sync_share_data(db, list(targets), force=force)
    except Exception as exc:  # noqa: BLE001
        error = str(exc) or exc.__class__.__name__
        logger.exception("[宽基ETF] 份额/净值后台同步失败")
    finally:
        try:
            db.close()
        finally:
            with _SYNC_LOCK:
                _SYNC_RUNNING = False
                _SYNC_STATE.update(
                    running=False,
                    state="error" if error else "done",
                    finished_at=_now_cn().isoformat(timespec="seconds"),
                    error=error,
                )


def _needs_sync(db: Session, targets: list[str]) -> bool:
    today = etf_share_service.today_cn().isoformat()
    now = _now_cn()
    due = [
        day
        for day in targets
        if day < today or (day == today and now.hour >= nt._PUBLISH_HOUR)
    ]
    if not due:
        return False
    last = due[-1]
    share_codes = (
        db.query(func.count(distinct(EtfShareSnapshot.code)))
        .filter(
            EtfShareSnapshot.code.in_(BROAD_CODES),
            EtfShareSnapshot.trade_date == last,
        )
        .scalar()
        or 0
    )
    nav_codes = (
        db.query(func.count(distinct(EtfNavSnapshot.code)))
        .filter(
            EtfNavSnapshot.code.in_(BROAD_CODES),
            EtfNavSnapshot.trade_date <= last,
        )
        .scalar()
        or 0
    )
    return int(share_codes) < len(BROAD_CODES) or int(nav_codes) < len(BROAD_CODES)


def _maybe_start_sync(
    db: Session, targets: list[str], *, force: bool = False
) -> dict[str, Any]:
    global _SYNC_RUNNING, _SYNC_LAST_ATTEMPT
    if not targets:
        return _sync_state_copy()
    now = time.monotonic()
    with _SYNC_LOCK:
        if _SYNC_RUNNING:
            return dict(_SYNC_STATE)
        if not force and (
            now - _SYNC_LAST_ATTEMPT < _SYNC_RETRY_S or not _needs_sync(db, targets)
        ):
            return dict(_SYNC_STATE)
        _SYNC_LAST_ATTEMPT = now
        _SYNC_RUNNING = True
        _SYNC_STATE.update(
            running=True,
            state="running",
            started_at=_now_cn().isoformat(timespec="seconds"),
            finished_at=None,
            error="",
        )
    thread = threading.Thread(
        target=_sync_worker,
        args=(tuple(targets), force),
        name="broad-etf-share-sync",
        daemon=True,
    )
    thread.start()
    return _sync_state_copy()


# ── 实时行情与告警 ────────────────────────────────────────────────────


def live_payload(db: Session, *, now: datetime | None = None) -> dict[str, Any]:
    now_cn = now.astimezone(_CN_TZ) if now else _now_cn()
    pool = pool_dicts()
    codes = [fund["code"] for fund in pool]
    try:
        quotes = fetch_etf_quotes(codes)
    except Exception:  # noqa: BLE001
        logger.exception("[宽基ETF] 实时行情抓取失败")
        quotes = {}
    snapshot = _latest_snapshot_map(db, codes)
    config = load_config(db)
    funds: list[dict[str, Any]] = []
    for fund in pool:
        code = fund["code"]
        quote = quotes.get(code) or {}
        meta = snapshot.get(code) or {}
        anomaly, reasons = evaluate_quote(quote, config) if quote else (None, [])
        funds.append(
            {
                "code": code,
                "name": fund["name"],
                "category": fund["category"],
                "category_label": fund["category_label"],
                "is_core": fund["is_core"],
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
        "updated_at": now_cn.isoformat(timespec="seconds"),
        "as_of": now_cn.isoformat(timespec="seconds"),
        "market_status": market_status("CN", now_cn),
        "is_trading_day": is_trading_day("CN", now_cn.date()),
        "funds": funds,
        "anomaly_count": sum(1 for fund in funds if fund.get("anomaly")),
        "alerts": _recent_alerts(db, codes=codes),
        "config": config,
    }


# ── 总览接口 ──────────────────────────────────────────────────────────


def get_dashboard(
    db: Session,
    *,
    date: str | None = None,
    days: int = 90,
    sections: Iterable[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    requested = set(sections) if sections else {
        "meta",
        "intraday",
        "live",
        "post_close",
        "config",
    }
    intraday_payload: dict[str, Any] | None = None
    if "meta" in requested or "intraday" in requested:
        try:
            intraday_payload = intraday_flow_service.get_payload(date, force=force)
        except ValueError:
            raise
        except Exception:  # noqa: BLE001
            logger.exception("[宽基ETF] 盘中放量数据获取失败")
            intraday_payload = None

    payload: dict[str, Any] = {"group": GROUP_ID}
    now_cn = _now_cn()
    if "meta" in requested:
        payload["meta"] = {
            "group_id": GROUP_ID,
            "date": intraday_payload.get("date")
            if intraday_payload
            else (date or etf_share_service.today_cn().isoformat()),
            "dates": intraday_payload.get("dates", []) if intraday_payload else [],
            "market_status": market_status("CN", now_cn),
            "is_live": bool(intraday_payload and intraday_payload.get("is_live")),
            "updated_at": intraday_payload.get("updated_at")
            if intraday_payload
            else now_cn.isoformat(timespec="seconds"),
            "categories": [
                {"id": key, "label": label}
                for key, label in intraday_flow_service.ATTRIBUTION_CATEGORIES
            ],
            "method_versions": {
                "intraday": "cluster_v1",
                "live": "quote_v1",
                "post_close": "share_nav_v1",
            },
        }
    if "intraday" in requested and intraday_payload is not None:
        intraday_copy = dict(intraday_payload)
        intraday_copy["group"] = GROUP_ID
        payload["intraday"] = intraday_copy

    live: dict[str, Any] | None = None
    if "live" in requested:
        live = live_payload(db)
        payload["live"] = live

    post_close: dict[str, Any] | None = None
    share_sync: dict[str, Any] = _sync_state_copy()
    missing_indices: list[dict[str, Any]] = []
    missing_funds: list[str] = []
    if intraday_payload is not None:
        missing_indices = list(intraday_payload.get("missing_indices") or [])
        missing_funds.extend(intraday_payload.get("missing_funds") or [])
    if "post_close" in requested:
        targets = etf_share_service.target_trade_dates(days)
        share_sync = _maybe_start_sync(db, targets, force=force)
        post_close = _post_close_for_targets(db, targets)
        payload["post_close"] = post_close
        missing_funds.extend(post_close["scopes"]["all"].get("missing_codes") or [])

    if "config" in requested:
        payload["config"] = load_config(db)

    all_scope = post_close["scopes"]["all"] if post_close else None
    complete = not missing_indices
    if all_scope is not None:
        complete = complete and bool(all_scope.get("coverage", {}).get("complete"))
    payload["coverage"] = {
        "complete": complete,
        "missing_indices": missing_indices,
        "missing_funds": sorted(set(missing_funds)),
        "share_sync": share_sync,
        "errors": [],
    }
    return payload


def refresh_dashboard(
    db: Session,
    *,
    date: str | None = None,
    days: int = 90,
    sections: Iterable[str] | None = None,
) -> dict[str, Any]:
    return get_dashboard(db, date=date, days=days, sections=sections, force=True)


# ── 定时扫描与盘后推送 ────────────────────────────────────────────────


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
        pool = pool_dicts()
        quotes = await asyncio.to_thread(fetch_etf_quotes, [f["code"] for f in pool])
        if not quotes:
            return {"triggered": 0, "skipped": "no_quotes"}
        fund_by_code = {fund["code"]: fund for fund in pool}
        utc_now = nt._utc_naive(now_cn)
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
                "scope": "broad_etf",
            }
            if dry_run:
                created.append(
                    {"code": code, "name": fund["name"], "kind": kind, "message": message}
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
            title = f"【国家队监测异动】{first['name']} {first['code']}"
        else:
            title = f"【国家队监测异动】{len(created)} 只 ETF 出现异动"
        lines = [f"- {item['message']}" for item in created]
        lines.append(
            "时间："
            + now_cn.strftime("%H:%M")
            + " · 口径：15 只宽基 ETF 的量比/成交额/IOPV 溢价异动，仅作线索。"
        )
        result = await _deliver(channels, title, "\n".join(lines))
        for item in created:
            row = db.get(NationalTeamAlert, item["id"])
            if row is not None:
                row.notified = bool(result.get("success"))
                row.notify_error = str(result.get("error") or "")[:256]
        db.commit()
        return {"triggered": len(created), "items": created, "notify": result}
    finally:
        db.close()


async def post_close_digest_once(*, now: datetime | None = None) -> dict[str, Any]:
    now_cn = now.astimezone(_CN_TZ) if now else _now_cn()
    today = now_cn.date().isoformat()
    if not is_trading_day("CN", now_cn.date()):
        return {"skipped": "non_trading_day"}
    if now_cn.hour < nt._DIGEST_HOUR:
        return {"skipped": "too_early"}
    db = SessionLocal()
    try:
        config = load_config(db)
        if not config.get("enabled"):
            return {"skipped": "disabled"}
        if not config.get("post_close_alerts"):
            return {"skipped": "post_close_disabled"}
        if nt._get_setting(db, nt._DAILY_DIGEST_KEY) == today:
            return {"skipped": "already_checked"}
        targets = etf_share_service.target_trade_dates(5)
        await asyncio.to_thread(_sync_share_data, db, targets, force=False)
        payload = _post_close_for_targets(db, targets)
        all_scope = payload["scopes"]["all"]
        core_scope = payload["scopes"]["core"]
        dates = all_scope.get("dates") or []
        if not dates or dates[-1] != today:
            return {"skipped": "not_published"}
        funds = [
            fund
            for fund in all_scope["funds"]
            if fund.get("latest_date") == today and fund.get("net_buy_yi") is not None
        ]
        if len(funds) < len(BROAD_CODES):
            return {"skipped": "partial"}
        net_daily = all_scope["series"].get("net_buy_daily") or []
        latest_net = net_daily[-1] if net_daily else None
        if latest_net is None:
            return {"skipped": "no_data"}
        core_net_daily = core_scope["series"].get("net_buy_daily") or []
        core_net = core_net_daily[-1] if core_net_daily else None
        threshold = float(config["daily_net_buy_threshold_yi"])
        max_fund = max(
            (abs(fund["net_buy_yi"]) for fund in funds), default=0.0
        )
        if abs(latest_net) < threshold and max_fund < threshold:
            nt._set_setting(db, nt._DAILY_DIGEST_KEY, today, "国家队监测最近一次盘后检查日期")
            db.commit()
            return {"skipped": "below_threshold", "net_buy_yi": latest_net}
        all_metrics = {item["id"]: item for item in all_scope["metrics"]}
        scale_latest = (all_metrics.get("scale_total") or {}).get("latest")
        top = sorted(
            funds, key=lambda fund: abs(fund["net_buy_yi"]), reverse=True
        )[:4]
        lines = [
            f"全池 15 只估算净申购 {latest_net:+.1f} 亿元"
            + (f" · 核心 11 只 {core_net:+.1f} 亿元" if core_net is not None else "")
            + (f" · 池内总规模 {scale_latest:.0f} 亿元" if scale_latest is not None else ""),
            "主要变动：",
        ]
        for fund in top:
            lines.append(
                f"- {fund['name']}({fund['code']}) 净申购 {fund['net_buy_yi']:+.1f} 亿元"
                f"（份额 {fund.get('delta') or 0:+.1f} 亿份）"
            )
        lines.append("口径：15 只宽基 ETF 盘后份额变化 × 单位净值估算，非实际账户持仓。")
        title = f"【国家队监测】盘后份额变动 {today}"
        content = "\n".join(lines)
        alert = NationalTeamAlert(
            alert_date=today,
            triggered_at=nt._utc_naive(now_cn),
            code="POOL",
            name="宽基ETF池",
            kind="daily_share",
            message=content.replace("\n", " "),
            detail={
                "net_buy_yi": latest_net,
                "core_net_buy_yi": core_net,
                "scale_yi": scale_latest,
                "scope": "broad_etf",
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
        nt._set_setting(db, nt._DAILY_DIGEST_KEY, today, "国家队监测最近一次盘后检查日期")
        db.commit()
        return {"triggered": True, "net_buy_yi": latest_net, "notify": result}
    finally:
        db.close()


async def send_test_notification(db: Session) -> dict[str, Any]:
    channels = _channel_configs(db)
    config = load_config(db)
    targets = etf_share_service.target_trade_dates(5)
    payload = _post_close_for_targets(db, targets)
    all_scope = payload["scopes"]["all"]
    core_scope = payload["scopes"]["core"]
    all_metrics = {item["id"]: item for item in all_scope["metrics"]}
    core_metrics = {item["id"]: item for item in core_scope["metrics"]}
    latest_net = (all_metrics.get("net_buy_daily") or {}).get("latest")
    core_net = (core_metrics.get("net_buy_daily") or {}).get("latest")
    scale_latest = (all_metrics.get("scale_total") or {}).get("latest")
    lines = ["国家队监测通知测试"]
    if latest_net is not None:
        lines.append(f"全池 15 只最新估算净申购：{latest_net:+.1f} 亿元")
    if core_net is not None:
        lines.append(f"核心 11 只最新估算净申购：{core_net:+.1f} 亿元")
    if scale_latest is not None:
        lines.append(f"池内 ETF 总规模：{scale_latest:.0f} 亿元")
    top = sorted(
        (
            fund
            for fund in all_scope["funds"]
            if fund.get("net_buy_yi") is not None
        ),
        key=lambda fund: abs(fund["net_buy_yi"]),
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
    result = await _deliver(channels, "【国家队监测】通知测试", "\n".join(lines))
    return result
