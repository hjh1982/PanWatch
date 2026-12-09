"""把晨报正文转成研报式飞书文档：浅蓝概览框 + 分区表格 / 策略段落。"""

from __future__ import annotations

import asyncio
import datetime
import logging
from typing import Any

from src.modules.research.announcements import feishu_doc
from src.platform.notifications.notifier import get_global_proxy
from src.platform.persistence.database import SessionLocal

logger = logging.getLogger(__name__)

BRIEF_HEADER = ("主题", "内容")
BRIEF_WIDTHS = [170, 530]
NO_TOPIC = "要点"
DISCLAIMER_MARKERS = ("不构成投资建议", "以上内容由AI生成", "基于公开信息整理")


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
            rows = [[
                [feishu_doc.text_run(BRIEF_HEADER[0], bold=True)],
                [feishu_doc.text_run(BRIEF_HEADER[1], bold=True)],
            ]]
            rows.extend([
                [[feishu_doc.text_run(topic, bold=True)], [feishu_doc.text_run(text)]]
                for topic, text in item["bullets"]
            ])
            section["table"] = {"rows": rows, "widths": BRIEF_WIDTHS}
        if item["paragraphs"]:
            section["paragraphs"] = item["paragraphs"]
        if "table" in section or "paragraphs" in section:
            sections.append(section)
    return sections


def _doc_title(title: str) -> str:
    base = title.strip("【】").replace("】", " ").strip()
    today = datetime.date.today()
    if today.strftime("%m月%d日") not in base:
        base = "%s %s" % (base, today.isoformat())
    return base


async def create_if_configured(*, title: str, content: str, subtitle: str = "") -> str:
    """未配置飞书应用或创建失败时返回空串，由调用方回退纯文本推送。"""

    def _load_config() -> feishu_doc.FeishuDocConfig | None:
        db = SessionLocal()
        try:
            return feishu_doc.load_config(db)
        finally:
            db.close()

    config = await asyncio.to_thread(_load_config)
    if config is None:
        return ""
    day = datetime.date.today().isoformat()
    callout: list[list[dict[str, Any]]] = [
        [feishu_doc.text_run("A股晨报速览", bold=True)],
    ]
    if subtitle:
        callout.append([feishu_doc.text_run(subtitle)])
    callout.append([feishu_doc.text_run("数据来源：盘前行情抓取 · 生成日期 %s" % day, italic=True, color=7)])
    try:
        return await feishu_doc.create_report_document(
            title=_doc_title(title),
            callout=callout,
            sections=brief_sections(content),
            footer="PanWatch 自动生成 · 基于公开信息整理，不构成投资建议。",
            empty_text="今日晨报正文为空。",
            config=config,
            proxy=get_global_proxy(),
        )
    except Exception:
        logger.exception("晨报飞书文档创建失败，回退为纯文本推送")
        return ""
