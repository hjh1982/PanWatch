"""ETF 份额、融资融券、煤炭与电解铝价格 API：目录、曲线与手动刷新。"""

import asyncio
import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.modules.market import (
    broad_etf_service,
    coal_price_service,
    dividend_watch_service,
    us_compare_service,
)
from src.modules.market.etf_share_service import catalog_payload
from src.modules.market.statistics_refresh import load_group_curve
from src.platform.persistence.database import get_db
from src.web.errors import api_error

logger = logging.getLogger(__name__)
router = APIRouter()


class CoalPricePointCommand(BaseModel):
    date: str
    price: float


def _coal_point_error(exc: ValueError):
    if isinstance(exc, coal_price_service.InvalidCoalDate):
        return api_error(400, "coal_price_date_invalid", "日期格式应为 YYYY-MM-DD")
    if isinstance(exc, coal_price_service.InvalidCoalPrice):
        return api_error(400, "coal_price_value_invalid", "价格需为大于 0 的整数")
    if isinstance(exc, coal_price_service.CoalPriceDateExists):
        return api_error(409, "coal_price_date_exists", "该日期已存在煤炭价格")
    if isinstance(exc, coal_price_service.CoalPriceNotFound):
        return api_error(404, "coal_price_not_found", "未找到该日期的煤炭价格")
    return api_error(400, "coal_price_invalid", "煤炭数据无效")


@router.get("/catalog")
async def etf_share_catalog():
    return catalog_payload()


@router.get("/curve")
async def etf_share_curve(
    group: str = Query(default="hs300"),
    days: int = Query(default=90, ge=5, le=1200),
    full: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: load_group_curve(db, group, days, force=False, full=full)
        )
    except ValueError as exc:
        raise api_error(400, "etf_share_group_invalid", "未知的 ETF 分组") from exc


@router.post("/refresh")
async def etf_share_refresh(
    group: str = Query(default="hs300"),
    days: int = Query(default=90, ge=5, le=1200),
    full: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: load_group_curve(db, group, days, force=True, full=full)
        )
    except ValueError as exc:
        raise api_error(400, "etf_share_group_invalid", "未知的 ETF 分组") from exc


class BroadEtfConfigCommand(BaseModel):
    enabled: bool | None = None
    intraday_alerts: bool | None = None
    post_close_alerts: bool | None = None
    volume_ratio_threshold: float | None = None
    premium_threshold_pct: float | None = None
    min_turnover_yi: float | None = None
    daily_net_buy_threshold_yi: float | None = None
    cooldown_minutes: int | None = None


def _section_list(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    return parts or None


@router.get("/broad-etf/dashboard")
async def broad_etf_dashboard(
    date: str | None = Query(default=None),
    days: int = Query(default=90, ge=5, le=1200),
    sections: str | None = Query(default=None),
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: broad_etf_service.get_dashboard(
                db,
                date=date,
                days=days,
                sections=_section_list(sections),
                force=refresh,
            )
        )
    except ValueError as exc:
        raise api_error(400, "broad_etf_date_invalid", str(exc)) from exc


@router.post("/broad-etf/refresh")
async def broad_etf_refresh(
    date: str | None = Query(default=None),
    days: int = Query(default=90, ge=5, le=1200),
    sections: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: broad_etf_service.refresh_dashboard(
                db,
                date=date,
                days=days,
                sections=_section_list(sections),
            )
        )
    except ValueError as exc:
        raise api_error(400, "broad_etf_date_invalid", str(exc)) from exc


@router.get("/broad-etf/config")
async def broad_etf_config_get(db: Session = Depends(get_db)):
    return await asyncio.to_thread(lambda: broad_etf_service.load_config(db))


@router.put("/broad-etf/config")
async def broad_etf_config(
    command: BroadEtfConfigCommand,
    db: Session = Depends(get_db),
):
    updates = {
        key: value
        for key, value in command.model_dump(exclude_unset=True).items()
        if value is not None
    }
    try:
        return await asyncio.to_thread(
            lambda: broad_etf_service.save_config(db, updates)
        )
    except ValueError as exc:
        raise api_error(400, "broad_etf_config_invalid", str(exc)) from exc


@router.post("/broad-etf/test-notify")
async def broad_etf_test_notify(db: Session = Depends(get_db)):
    return await broad_etf_service.send_test_notification(db)


@router.get("/us-compare")
async def etf_share_us_compare(
    symbols: str = Query(
        default=",".join(us_compare_service.DEFAULT_SYMBOLS),
        max_length=120,
    ),
    period: str = Query(default="ytd", alias="range"),
    refresh: bool = Query(default=False),
):
    try:
        return await asyncio.to_thread(
            lambda: us_compare_service.get_compare_payload(
                symbols, period, force=refresh
            )
        )
    except ValueError as exc:
        raise api_error(400, "us_compare_invalid", str(exc)) from exc


@router.post("/coal/points")
async def create_coal_price_point(
    command: CoalPricePointCommand,
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: coal_price_service.create_point(db, command.date, command.price)
        )
    except ValueError as exc:
        raise _coal_point_error(exc) from exc


@router.put("/coal/points/{original_day}")
async def update_coal_price_point(
    original_day: str,
    command: CoalPricePointCommand,
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(
            lambda: coal_price_service.update_point(
                db, original_day, command.date, command.price
            )
        )
    except ValueError as exc:
        raise _coal_point_error(exc) from exc


class DividendWatchItemCommand(BaseModel):
    symbol: str
    name: str = ""
    market: str = "CN"


class DividendWatchUpdateCommand(BaseModel):
    committed_payout_ratio: float | None = None
    committed_expiry_year: int | None = None


def _dividend_watch_error(exc: ValueError):
    if isinstance(exc, dividend_watch_service.DividendWatchNotFound):
        return api_error(404, "dividend_watch_not_found", str(exc))
    if isinstance(exc, dividend_watch_service.DividendWatchExists):
        return api_error(409, "dividend_watch_exists", str(exc))
    return api_error(400, "dividend_watch_invalid", str(exc))


def _dividend_watch_item_payload(item) -> dict:
    return {
        "id": item.id,
        "symbol": item.symbol,
        "name": item.name,
        "market": item.market,
        "committed_payout_ratio": item.committed_payout_ratio,
        "committed_expiry_year": item.committed_expiry_year,
    }


@router.post("/dividend-watch/items")
async def create_dividend_watch_item(
    command: DividendWatchItemCommand,
    db: Session = Depends(get_db),
):
    try:
        item = await asyncio.to_thread(
            lambda: dividend_watch_service.add_item(
                db, command.symbol, command.name, command.market
            )
        )
    except ValueError as exc:
        raise _dividend_watch_error(exc) from exc
    return _dividend_watch_item_payload(item)


@router.patch("/dividend-watch/items/{item_id}")
async def update_dividend_watch_item(
    item_id: int,
    command: DividendWatchUpdateCommand,
    db: Session = Depends(get_db),
):
    try:
        updates = command.model_dump(exclude_unset=True)
        item = await asyncio.to_thread(
            lambda: dividend_watch_service.update_item(db, item_id, **updates)
        )
    except ValueError as exc:
        raise _dividend_watch_error(exc) from exc
    return _dividend_watch_item_payload(item)


@router.delete("/dividend-watch/items/{item_id}")
async def delete_dividend_watch_item(
    item_id: int,
    db: Session = Depends(get_db),
):
    try:
        await asyncio.to_thread(dividend_watch_service.remove_item, db, item_id)
    except ValueError as exc:
        raise _dividend_watch_error(exc) from exc
    return {"ok": True}
