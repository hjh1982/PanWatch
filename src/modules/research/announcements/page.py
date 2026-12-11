"""把公告摘要渲染为 PanWatch 公开报告页。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from src.platform.reports import (
    create_report,
    public_base_url,
    render_report_document,
    report_url,
)

FOOTER = "PanWatch 自动生成 · 数据来源：东方财富 · 不构成投资建议。"


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def digest_sections(digest: dict[str, Any]) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    for section in digest.get("sections") or []:
        items = section.get("items") or []
        rows: list[list[dict[str, Any]]] = []
        for item in items:
            level = int(item.get("importance") or 0)
            rows.append([
                {"text": item.get("time") or "", "class": "when"},
                {"text": item.get("display") or "", "class": "company"},
                {
                    "text": _clean(item.get("title")),
                    "url": (item.get("url") or "").strip(),
                    "badge": item.get("importance_label") if level >= 2 else "",
                    "level": level,
                },
            ])
        sections.append({
            "heading": "%s（%d）" % (section.get("title") or "", len(items)),
            "table": {"headers": ["公告日期", "公司", "公告"], "rows": rows},
        })
    return sections


def create_digest_page(db: Session, digest: dict[str, Any], *, request_base: str = "") -> tuple[str, str]:
    """返回 (报告链接, 绝对地址前缀)；前缀为空表示只能站内打开。"""
    day = str(digest.get("generated_at", ""))[:10]
    title = "公告摘要 %s" % day
    callout = [
        {"text": "市场公告速览", "class": "lead"},
        {
            "text": "共 %s 条公告 · 重要 %s 条 · 例行 %s 条" % (
                digest.get("total", 0), digest.get("important", 0), digest.get("routine", 0),
            ),
        },
        {"text": "数据来源：东方财富 · 生成日期 %s" % day, "class": "muted"},
    ]
    html = render_report_document(
        kicker="PanWatch · 公告摘要",
        title=title,
        callout=callout,
        sections=digest_sections(digest),
        footer=FOOTER,
        empty_text="该时间段内没有需要关注的公告。",
    )
    token = create_report(db, kind="announcement_digest", title=title, html=html)
    base = public_base_url(db, request_base)
    return report_url(token, base), base
