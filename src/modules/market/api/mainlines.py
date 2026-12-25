"""每日主线日历 API：按月查询、触发回填与查看回填进度。"""

import asyncio

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.modules.market import mainline_service
from src.platform.persistence.database import get_db
from src.web.errors import api_error

router = APIRouter()


class RebuildRequest(BaseModel):
    months: int = Field(default=6, ge=1, le=24)


@router.get("/month")
async def mainline_month(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(mainline_service.month_payload, db, month)
    except ValueError as exc:
        raise api_error(400, "mainline_month_invalid", str(exc)) from exc


@router.post("/rebuild")
async def mainline_rebuild(payload: RebuildRequest | None = None):
    months = payload.months if payload else 6
    return await asyncio.to_thread(mainline_service.start_rebuild, months)


@router.get("/rebuild/status")
async def mainline_rebuild_status():
    return mainline_service.get_status()
