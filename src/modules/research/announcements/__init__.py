"""公告分析模块：东财公告抓取、规则分类、AI 解读与摘要。"""

from .collector import AnnouncementItem, fetch_announcements, fetch_fulltext, parse_items
from .rules import CATEGORY_TITLES, DEFAULT_RULES, IMPORTANCE_LABELS, MAIL_CATEGORIES, Rule, classify
from .service import (
    analyze_recent,
    analyze_record,
    build_digest,
    query_records,
    record_to_dict,
    refresh,
    render_text,
    stats,
    upsert_items,
)

__all__ = [
    "AnnouncementItem",
    "CATEGORY_TITLES",
    "DEFAULT_RULES",
    "IMPORTANCE_LABELS",
    "MAIL_CATEGORIES",
    "Rule",
    "analyze_recent",
    "analyze_record",
    "build_digest",
    "classify",
    "fetch_announcements",
    "fetch_fulltext",
    "parse_items",
    "query_records",
    "record_to_dict",
    "refresh",
    "render_text",
    "stats",
    "upsert_items",
]
