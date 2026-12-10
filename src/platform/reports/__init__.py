"""公开报告页：把公告摘要 / 晨报渲染成免登录网页并生成可推送的链接。"""

from .render import render_report_document
from .store import create_report, get_report, public_base_url, report_url

__all__ = [
    "create_report",
    "get_report",
    "public_base_url",
    "render_report_document",
    "report_url",
]
