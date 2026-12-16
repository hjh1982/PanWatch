"""公告独立数据库：data/announcements.db，与行情/交易主库分离。"""

from __future__ import annotations

import logging
import os
import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from src.platform.persistence.database import DB_PATH as MAIN_DB_PATH
from src.platform.persistence.database import SQLITE_BUSY_TIMEOUT_MS

from .models import AnnouncementBase

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(MAIN_DB_PATH), "announcements.db")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    echo=False,
    connect_args={
        "timeout": SQLITE_BUSY_TIMEOUT_MS / 1_000,
        "check_same_thread": False,
    },
    poolclass=NullPool,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


SessionLocal = sessionmaker(bind=engine)


def get_announcement_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_announcements_db() -> None:
    """建表，并把主库遗留的 announcement_records 一次性搬过来。"""
    AnnouncementBase.metadata.create_all(bind=engine)
    _ensure_buyback_columns()
    _migrate_legacy_table()


def _ensure_buyback_columns() -> None:
    conn = sqlite3.connect(DB_PATH, timeout=SQLITE_BUSY_TIMEOUT_MS / 1_000)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(buyback_cancel_records)")}
        migrations = {
            "purpose": "ALTER TABLE buyback_cancel_records ADD COLUMN purpose TEXT DEFAULT ''",
            "progress_pct": "ALTER TABLE buyback_cancel_records ADD COLUMN progress_pct FLOAT",
            "manual_edited": "ALTER TABLE buyback_cancel_records ADD COLUMN manual_edited BOOLEAN NOT NULL DEFAULT 0",
            "deleted": "ALTER TABLE buyback_cancel_records ADD COLUMN deleted BOOLEAN NOT NULL DEFAULT 0",
        }
        for column, sql in migrations.items():
            if column not in columns:
                conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


def _migrate_legacy_table() -> None:
    if not os.path.exists(MAIN_DB_PATH):
        return
    conn = sqlite3.connect(DB_PATH, timeout=SQLITE_BUSY_TIMEOUT_MS / 1_000)
    try:
        conn.execute("ATTACH DATABASE ? AS legacy", (MAIN_DB_PATH,))
        exists = conn.execute(
            "SELECT 1 FROM legacy.sqlite_master WHERE type='table' AND name='announcement_records'"
        ).fetchone()
        if not exists:
            return
        legacy_count = conn.execute("SELECT COUNT(*) FROM legacy.announcement_records").fetchone()[0]
        conn.execute(
            "INSERT OR IGNORE INTO announcement_records SELECT * FROM legacy.announcement_records"
        )
        conn.commit()
        copied = conn.execute("SELECT COUNT(*) FROM announcement_records").fetchone()[0]
        if copied < legacy_count:
            raise RuntimeError(
                f"公告数据迁移不完整：主库 {legacy_count} 行，独立库 {copied} 行"
            )
        conn.execute("DROP TABLE legacy.announcement_records")
        conn.commit()
        logger.info("公告数据已迁移至独立库 %s（%s 行）", DB_PATH, copied)
    finally:
        try:
            conn.execute("DETACH DATABASE legacy")
        except sqlite3.Error:
            pass
        conn.close()