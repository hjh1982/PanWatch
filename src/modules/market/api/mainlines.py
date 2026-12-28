"""每日主线日历 API：按月查询。"""

import asyncio

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.modules.market import mainline_service
from src.platform.persistence.database import get_db
from src.web.errors import api_error

router = APIRouter()


@router.get("/month")
async def mainline_month(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    try:
        return await asyncio.to_thread(mainline_service.month_payload, db, month)
    except ValueError as exc:
        raise api_error(400, "mainline_month_invalid", str(exc)) from exc
