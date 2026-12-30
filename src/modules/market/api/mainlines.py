"""每日主线日历 API：按月查询，支持手动刷新当日与回填整月。"""

import asyncio
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.modules.market import mainline_service
from src.platform.persistence.database import get_db
from src.web.errors import api_error

router = APIRouter()


class RefreshDayRequest(BaseModel):
    day: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class RefreshMonthRequest(BaseModel):
    month: str = Field(..., pattern=r"^\d{4}-\d{2}$")


@router.get("/month")
async def mainline_month(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(mainline_service.month_payload, db, month)
    except ValueError as exc:
        raise api_error(400, "mainline_month_invalid", str(exc)) from exc


@router.post("/refresh")
async def refresh_mainline_day(req: RefreshDayRequest, db: Session = Depends(get_db)):
    """手动刷新指定交易日；day 为空时刷新最新可评分日。"""
    try:
        day = date.fromisoformat(req.day) if req.day else None
        return await asyncio.to_thread(mainline_service.refresh_day, day, None, db)
    except mainline_service.MainlineUnavailable as exc:
        raise api_error(503, "mainline_source_unavailable", str(exc)) from exc
    except ValueError as exc:
        raise api_error(400, "mainline_day_invalid", str(exc)) from exc


@router.post("/refresh-month")
async def refresh_mainline_month(req: RefreshMonthRequest, db: Session = Depends(get_db)):
    """回填指定月份的交易日主线（当前月只算到最新可评分日）。"""
    try:
        return await asyncio.to_thread(mainline_service.refresh_month, req.month, None, db)
    except mainline_service.MainlineUnavailable as exc:
        raise api_error(503, "mainline_source_unavailable", str(exc)) from exc
    except ValueError as exc:
        raise api_error(400, "mainline_month_invalid", str(exc)) from exc
