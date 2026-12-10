"""报告页持久化与公开链接解析。"""

from __future__ import annotations

import logging
import os
import secrets

from sqlalchemy.orm import Session

from src.platform.persistence.models import AppSettings, ReportPage

logger = logging.getLogger(__name__)

BASE_URL_KEY = "panwatch_base_url"


def create_report(db: Session, *, kind: str, title: str, html: str) -> str:
    """保存报告并返回不可枚举的随机 token。"""
    token = secrets.token_urlsafe(18)
    db.add(ReportPage(token=token, kind=kind, title=title, html=html))
    db.flush()
    return token


def get_report(db: Session, token: str) -> ReportPage | None:
    return db.query(ReportPage).filter(ReportPage.token == token).first()


def public_base_url(db: Session | None = None, request_base: str = "") -> str:
    """公开访问地址优先级：设置项 > 本次请求的 origin > 环境变量。"""
    base = ""
    if db is not None:
        try:
            row = db.query(AppSettings).filter(AppSettings.key == BASE_URL_KEY).first()
            base = (row.value if row and row.value else "").strip().rstrip("/")
        except Exception as exc:  # noqa: BLE001 — 表缺失/DB 未就绪时降级为请求地址
            logger.debug("读取 %s 失败，降级: %s", BASE_URL_KEY, exc)
            base = ""
    if not base:
        base = (request_base or "").strip().rstrip("/")
    if not base:
        base = (os.getenv("PANWATCH_BASE_URL") or "").strip().rstrip("/")
    return base


def report_url(token: str, base_url: str) -> str:
    """有公开地址时给绝对链接，否则给站内相对路径（通知中心可直接打开）。"""
    path = "/reports/%s" % token
    return "%s%s" % (base_url, path) if base_url else path
