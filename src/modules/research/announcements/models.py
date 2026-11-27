"""公告表模型：独立于主库的 ORM Base，仅在 announcements.db 中建表。"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Column, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func


class AnnouncementBase(DeclarativeBase):
    pass


class AnnouncementRecord(AnnouncementBase):
    """A股公告（东财 art_code 幂等），含规则分类与可选 AI 解读。"""

    __tablename__ = "announcement_records"
    __table_args__ = (
        Index("ix_announcement_notice_date", "notice_date"),
        Index("ix_announcement_importance", "importance", "notice_date"),
    )

    art_code = Column(String(32), primary_key=True)
    symbols = Column(JSON, default=list)
    names = Column(JSON, default=list)
    title = Column(Text, nullable=False, default="")
    # 东财披露时间按北京时间解析后存为 UTC（SQLite 丢失时区）
    notice_date = Column(DateTime, nullable=False)
    column_type = Column(String, default="")
    event_type = Column(String(24), default="notice")
    importance = Column(Integer, nullable=False, default=0)
    categories = Column(JSON, default=list)
    suppressed = Column(Boolean, nullable=False, default=False)
    url = Column(Text, default="")
    pdf_url = Column(Text, default="")
    summary = Column(Text, default="")
    impact = Column(Text, default="")
    tone = Column(String(8), default="")
    fulltext = Column(Text, default="")
    llm_model = Column(String(64), default="")
    fetched_at = Column(DateTime, server_default=func.now())
    analyzed_at = Column(DateTime, nullable=True)