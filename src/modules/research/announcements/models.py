"""公告表模型：独立于主库的 ORM Base，仅在 announcements.db 中建表。"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, Index, Integer, String, Text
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


class BuybackCancelRecord(AnnouncementBase):
    """回购注销事件：从公告标题/全文提取比例、金额与进度，供机会页展示。"""

    __tablename__ = "buyback_cancel_records"
    __table_args__ = (
        Index("ix_buyback_symbol_date", "symbol", "notice_date"),
        Index("ix_buyback_notice_date", "notice_date"),
    )

    art_code = Column(String(32), primary_key=True)
    symbol = Column(String(16), nullable=False)
    name = Column(String(64), default="")
    title = Column(Text, default="")
    notice_date = Column(DateTime, nullable=False)
    ratio_pct = Column(Float, nullable=True)
    amount_yuan = Column(Float, nullable=True)
    # 回购用途（如注销并减少注册资本、限制性股票回购注销）
    purpose = Column(Text, default="")
    # 回购进度：已回购金额 ÷ 公告计划回购金额（区间取上限），百分比
    progress_pct = Column(Float, nullable=True)
    progress = Column(String(16), nullable=False, default="announced")
    url = Column(Text, default="")
    manual_edited = Column(Boolean, nullable=False, default=False)
    deleted = Column(Boolean, nullable=False, default=False)
    synced_at = Column(DateTime, server_default=func.now(), onupdate=func.now())