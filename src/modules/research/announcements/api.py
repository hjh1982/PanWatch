"""公告分析 API：列表/摘要/刷新/AI 解读/手动推送。"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from src.platform.ai.ai_failover import get_configured_failover_client
from src.platform.persistence.database import get_db
from src.web.errors import ai_api_error

from . import service
from .scheduler import run_daily
from .storage import SessionLocal, get_announcement_db

logger = logging.getLogger(__name__)
router = APIRouter()


class RefreshRequest(BaseModel):
    days: int = Field(default=2, ge=1, le=30)
    symbols: list[str] | None = Field(default=None, description="只抓这些股票，默认全市场")


class AnalyzeRequest(BaseModel):
    days: int = Field(default=2, ge=1, le=30)
    limit: int = Field(default=10, ge=1, le=50)
    min_importance: int = Field(default=2, ge=0, le=3)
    reanalyze: bool = False
    model_id: int | None = None


class AnalyzeOneRequest(BaseModel):
    model_id: int | None = None


class PushRequest(BaseModel):
    days: int = Field(default=1, ge=1, le=7)


class RunRequest(BaseModel):
    days: int = Field(default=2, ge=1, le=30)
    analyze_limit: int = Field(default=10, ge=0, le=50)


@router.get("")
async def list_announcements(
    days: int = Query(default=3, ge=1, le=60),
    start: str = Query(default="", description="YYYY-MM-DD"),
    end: str = Query(default="", description="YYYY-MM-DD"),
    symbols: str = Query(default="", description="股票代码，逗号分隔"),
    categories: str = Query(default="", description="规则分类，逗号分隔"),
    min_importance: int = Query(default=0, ge=0, le=3),
    keyword: str = Query(default=""),
    include_suppressed: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_announcement_db),
):
    """公告列表（按重要度/时间倒序）。"""
    return service.query_records(
        db,
        days=days,
        start=start or None,
        end=end or None,
        symbols=[item for item in symbols.split(",") if item.strip()],
        categories=[item for item in categories.split(",") if item.strip()],
        min_importance=min_importance,
        keyword=keyword,
        include_suppressed=include_suppressed,
        limit=limit,
        offset=offset,
    )


@router.get("/stats")
async def announcement_stats(
    days: int = Query(default=3, ge=1, le=60),
    db: Session = Depends(get_announcement_db),
):
    return service.stats(db, days=days)


@router.get("/digest")
async def announcement_digest(
    days: int = Query(default=1, ge=1, le=7),
    db: Session = Depends(get_announcement_db),
):
    """按持仓/自选/重要度/分类分组的摘要。"""
    digest = service.build_digest(db, days=days)
    digest["text"] = service.render_text(digest)
    return digest


def _refresh_blocking(days: int, symbols: list[str] | None) -> dict:
    db = SessionLocal()
    try:
        stats = service.refresh(db, days=days, symbols=symbols)
        stats["stats"] = service.stats(db, days=days)
        return stats
    finally:
        db.close()


@router.post("/refresh")
async def refresh_announcements(req: RefreshRequest):
    """抓取并分类最近 N 天公告（只落库，不调用 AI）。"""
    return await asyncio.to_thread(_refresh_blocking, req.days, req.symbols)


@router.post("/run")
async def run_announcements(req: RunRequest):
    """手动执行每日流程：抓取 → AI 解读 → 推送摘要。"""
    return await run_daily(days=req.days, analyze_limit=req.analyze_limit)


@router.post("/analyze")
async def analyze_announcements(
    req: AnalyzeRequest,
    db: Session = Depends(get_announcement_db),
    main_db: Session = Depends(get_db),
):
    """批量对重要公告补全文并调用 AI 解读（单条失败不影响其余）。"""
    try:
        client = get_configured_failover_client(main_db, req.model_id)
        return await service.analyze_recent(
            db,
            client,
            days=req.days,
            limit=req.limit,
            min_importance=req.min_importance,
            reanalyze=req.reanalyze,
        )
    except Exception as exc:
        raise ai_api_error(exc) from exc


@router.get("/{art_code}")
async def announcement_detail(art_code: str, db: Session = Depends(get_announcement_db)):
    """单条公告详情（全文缺失时按需补全）。"""
    record = db.get(service.AnnouncementRecord, art_code)
    if record is None:
        raise HTTPException(status_code=404, detail="公告不存在")
    if not record.fulltext:
        await asyncio.to_thread(service.fetch_missing_fulltext, art_code)
        db.refresh(record)
    return service.record_to_dict(record, include_fulltext=True)


@router.post("/{art_code}/analyze")
async def analyze_one(
    art_code: str,
    req: AnalyzeOneRequest | None = None,
    db: Session = Depends(get_announcement_db),
    main_db: Session = Depends(get_db),
):
    """对单条公告补全文并调用 AI 解读。"""
    try:
        client = get_configured_failover_client(main_db, req.model_id if req else None)
        result = await service.analyze_record(db, art_code, client)
    except Exception as exc:
        raise ai_api_error(exc) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="公告不存在")
    return result


@router.post("/push")
async def push_digest(
    req: PushRequest,
    request: Request,
    db: Session = Depends(get_announcement_db),
):
    """把当前摘要生成报告页并推送到已启用的通知渠道（手动触发）。"""
    result = await service.push_digest(db, days=req.days, base_url=str(request.base_url))
    if not result["channels"]:
        raise HTTPException(status_code=400, detail="没有可用的通知渠道")
    return result
