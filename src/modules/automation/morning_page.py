"""把晨报正文渲染为 PanWatch 公开报告页。"""

from __future__ import annotations

import datetime
from typing import Any

from src.platform.persistence.database import SessionLocal
from src.platform.reports import (
    create_report,
    public_base_url,
    render_report_document,
    report_url,
)

NO_TOPIC = "要点"
DISCLAIMER_MARKERS = ("不构成投资建议", "以上内容由AI生成", "基于公开信息整理")
FOOTER = "PanWatch 自动生成 · 基于公开信息整理，不构成投资建议。"


def _split_bullet(text: str) -> tuple[str, str]:
    for separator in ("：", ":"):
        if separator in text:
            topic, content = text.split(separator, 1)
            return topic.strip(), content.strip()
    return NO_TOPIC, text.strip()


def brief_sections(content: str) -> list[dict[str, Any]]:
    """按「**分区标题**」切分晨报：条目转为表格行，其余段落保留为正文。"""
    collected: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in (content or "").splitlines():
        line = raw.strip()
        if not line or any(marker in line for marker in DISCLAIMER_MARKERS) or line.startswith("⚠️"):
            continue
        if line.startswith("**") and line.endswith("**") and len(line) > 4:
            current = {"heading": line.strip("*").strip(), "bullets": [], "paragraphs": []}
            collected.append(current)
        elif current is not None:
            if line[0] in "·•":
                current["bullets"].append(_split_bullet(line[1:].strip()))
            else:
                current["paragraphs"].append(line)

    sections: list[dict[str, Any]] = []
    for item in collected:
        section: dict[str, Any] = {"heading": item["heading"]}
        if item["bullets"]:
            section["table"] = {
                "headers": ["主题", "内容"],
                "rows": [[{"text": topic}, {"text": text}] for topic, text in item["bullets"]],
            }
        if item["paragraphs"]:
            section["paragraphs"] = item["paragraphs"]
        if "table" in section or "paragraphs" in section:
            sections.append(section)
    return sections


def report_title(title: str) -> str:
    """【A股晨报】11月10日 星期二 → A股晨报 11月10日 星期二；缺日期时补上。"""
    base = title.strip("【】").replace("】", " ").strip()
    today = datetime.date.today()
    if today.strftime("%m月%d日") not in base:
        base = "%s %s" % (base, today.isoformat())
    return base


def create_morning_page(*, title: str, content: str, subtitle: str = "") -> str:
    """未配置公开地址时返回空串，由调用方回退纯文本推送。"""
    db = SessionLocal()
    try:
        base = public_base_url(db)
        if not base:
            return ""
        day = datetime.date.today().isoformat()
        callout = [{"text": "A股晨报速览", "class": "lead"}]
        if subtitle:
            callout.append({"text": subtitle})
        callout.append({"text": "数据来源：盘前行情抓取 · 生成日期 %s" % day, "class": "muted"})
        doc_title = report_title(title)
        html = render_report_document(
            kicker="PanWatch · 每日晨报",
            title=doc_title,
            callout=callout,
            sections=brief_sections(content),
            footer=FOOTER,
            empty_text="今日晨报正文为空。",
        )
        token = create_report(db, kind="morning_report", title=doc_title, html=html)
        db.commit()
        return report_url(token, base)
    finally:
        db.close()
