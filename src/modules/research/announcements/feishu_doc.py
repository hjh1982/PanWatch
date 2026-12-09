"""把公告摘要写成飞书云文档（docx），返回可分享的文档链接。"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from src.platform.persistence.models import AppSettings

logger = logging.getLogger(__name__)

FEISHU_API = "https://open.feishu.cn/open-apis"
DOC_URL = "https://feishu.cn/docx/{document_id}"
MAX_CHILDREN = 50

CONFIG_KEYS = ("feishu_app_id", "feishu_app_secret", "feishu_folder_token")


class FeishuDocError(RuntimeError):
    pass


@dataclass(frozen=True)
class FeishuDocConfig:
    app_id: str
    app_secret: str
    folder_token: str = ""


def load_config(db: Session) -> FeishuDocConfig | None:
    """三项配置缺一不启用；app_id/app_secret 必须齐全。"""
    rows = {
        row.key: (row.value or "").strip()
        for row in db.query(AppSettings).filter(AppSettings.key.in_(CONFIG_KEYS))
    }
    app_id = rows.get("feishu_app_id", "")
    app_secret = rows.get("feishu_app_secret", "")
    if not app_id or not app_secret:
        return None
    return FeishuDocConfig(app_id=app_id, app_secret=app_secret, folder_token=rows.get("feishu_folder_token", ""))


CALLOUT_BG = 5  # 浅蓝
CALLOUT_EMOJI = "bar_chart"  # 📊
TAG_COLORS = {3: 1, 2: 2}  # 重要=红，关注=橙


def text_run(content: str, *, bold: bool = False, italic: bool = False, link: str = "",
             color: int | None = None) -> dict[str, Any]:
    style: dict[str, Any] = {}
    if bold:
        style["bold"] = True
    if italic:
        style["italic"] = True
    if color:
        style["text_color"] = color
    if link:
        # 飞书要求 link.url 做 url_encode
        style["link"] = {"url": quote(link, safe="")}
    run: dict[str, Any] = {"content": content}
    if style:
        run["text_element_style"] = style
    return {"text_run": run}


def _text_block(content: str, *, bold: bool = False, italic: bool = False, color: int | None = None) -> dict[str, Any]:
    return {"block_type": 2, "text": {"elements": [text_run(content, bold=bold, italic=italic, color=color)], "style": {}}}


def _heading_block(level: int, content: str) -> dict[str, Any]:
    key = f"heading{level}"
    return {"block_type": 2 + level, key: {"elements": [text_run(content)], "style": {}}}


def _overview_callout() -> dict[str, Any]:
    return {"block_type": 19, "callout": {"background_color": CALLOUT_BG, "emoji_id": CALLOUT_EMOJI}}


def overview_blocks(digest: dict[str, Any]) -> list[dict[str, Any]]:
    """文档顶部的研报式概览框内容：标题 + 关键数字 + 来源日期。"""
    return [
        _text_block("市场公告速览", bold=True),
        {
            "block_type": 2,
            "text": {
                "elements": [
                    text_run("共 %s 条公告" % digest.get("total", 0)),
                    text_run("  ·  "),
                    text_run("重要 %s 条" % digest.get("important", 0), bold=True, color=TAG_COLORS[3]),
                    text_run("  ·  "),
                    text_run("例行 %s 条" % digest.get("routine", 0)),
                ],
                "style": {},
            },
        },
        _text_block(
            "数据来源：东方财富 · 生成日期 %s" % str(digest.get("generated_at", ""))[:10],
            italic=True,
            color=7,
        ),
    ]


TABLE_HEADER = ("公司", "公告")
TABLE_WIDTHS = [150, 550]
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_DELAYS = (0.4, 0.8, 1.6, 3.0, 5.0)


def _table_block(row_size: int, columns: int, widths: list[int]) -> dict[str, Any]:
    return {
        "block_type": 31,
        "table": {
            "property": {
                "row_size": row_size,
                "column_size": columns,
                "column_width": widths,
                "header_row": True,
            },
        },
    }


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def _section_rows(items: list[dict[str, Any]]) -> list[list[list[dict[str, Any]]]]:
    """表格行：首行表头，其后每条公告一行（公司 / 标题即原文链接）。"""
    rows: list[list[list[dict[str, Any]]]] = [[[text_run(name, bold=True)] for name in TABLE_HEADER]]
    for item in items:
        level = int(item.get("importance") or 0)
        url = (item.get("url") or "").strip()
        title = [text_run(_clean(item.get("title")), link=url)]
        if level >= 2:
            title.append(text_run(" [%s]" % item.get("importance_label", ""), bold=True, color=TAG_COLORS.get(level)))
        rows.append([
            [text_run(item.get("display") or "", bold=True)],
            title,
        ])
    return rows


def digest_outline(digest: dict[str, Any]) -> list[dict[str, Any]]:
    """分区标题 + 表格行，供逐节建表使用；没有分区时返回空列表。"""
    return [
        {
            "heading": "%s（%d）" % (section.get("title") or "", len(section.get("items") or [])),
            "rows": _section_rows(section.get("items") or []),
        }
        for section in digest.get("sections") or []
    ]


def _check(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("code") != 0:
        raise FeishuDocError("飞书接口失败[%s]: %s" % (payload.get("code"), payload.get("msg")))
    return payload.get("data") or {}


async def _request(client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    """飞书限流返回 429/5xx 空响应，按退避重试；串行调用避免并发触发频率限制。"""
    response = None
    for delay in (0.0,) + RETRY_DELAYS:
        if delay:
            await asyncio.sleep(delay)
        response = await client.request(method, url, **kwargs)
        if response.status_code not in RETRY_STATUS:
            return response
    return response


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        return response.json()
    except ValueError as exc:
        raise FeishuDocError("飞书接口返回异常[HTTP %s]" % response.status_code) from exc


async def _tenant_token(client: httpx.AsyncClient, config: FeishuDocConfig) -> str:
    response = await _request(
        client, "POST",
        f"{FEISHU_API}/auth/v3/tenant_access_token/internal",
        json={"app_id": config.app_id, "app_secret": config.app_secret},
    )
    payload = _json(response)
    # tenant_access_token 与 code 同级，不在 data 里
    if payload.get("code") != 0:
        raise FeishuDocError("飞书接口失败[%s]: %s" % (payload.get("code"), payload.get("msg")))
    token = payload.get("tenant_access_token") or ""
    if not token:
        raise FeishuDocError("飞书未返回 tenant_access_token")
    return token


async def _create_document(client: httpx.AsyncClient, token: str, config: FeishuDocConfig, title: str) -> str:
    body: dict[str, Any] = {"title": title}
    if config.folder_token:
        body["folder_token"] = config.folder_token
    response = await _request(
        client, "POST",
        f"{FEISHU_API}/docx/v1/documents",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
    )
    document_id = (_check(_json(response)).get("document") or {}).get("document_id") or ""
    if not document_id:
        raise FeishuDocError("飞书未返回 document_id")
    return document_id


async def _append_blocks(client: httpx.AsyncClient, token: str, document_id: str, blocks: list[dict[str, Any]],
                         *, parent_id: str = "", start: int = 0) -> list[dict[str, Any]]:
    created: list[dict[str, Any]] = []
    parent = parent_id or document_id
    for offset in range(0, len(blocks), MAX_CHILDREN):
        response = await _request(
            client, "POST",
            f"{FEISHU_API}/docx/v1/documents/{document_id}/blocks/{parent}/children",
            headers={"Authorization": f"Bearer {token}"},
            json={"index": start + offset, "children": blocks[offset:offset + MAX_CHILDREN]},
        )
        created.extend(_check(_json(response)).get("children") or [])
    return created


async def _get_children(client: httpx.AsyncClient, token: str, document_id: str, block_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page_token = ""
    while True:
        params: dict[str, Any] = {"page_size": 500}
        if page_token:
            params["page_token"] = page_token
        response = await _request(
            client, "GET",
            f"{FEISHU_API}/docx/v1/documents/{document_id}/blocks/{block_id}/children",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        data = _check(_json(response))
        items.extend(data.get("items") or [])
        page_token = data.get("page_token") or ""
        if not data.get("has_more"):
            return items


async def _text_block_ids(client: httpx.AsyncClient, token: str, document_id: str) -> dict[str, str]:
    """一次性列出文档内文本块，返回 单元格 block_id -> 文本块 block_id。"""
    mapping: dict[str, str] = {}
    page_token = ""
    while True:
        params: dict[str, Any] = {"page_size": 500}
        if page_token:
            params["page_token"] = page_token
        response = await _request(
            client, "GET",
            f"{FEISHU_API}/docx/v1/documents/{document_id}/blocks",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        data = _check(_json(response))
        for block in data.get("items") or []:
            if block.get("block_type") == 2:
                mapping[block.get("parent_id") or ""] = block.get("block_id")
        page_token = data.get("page_token") or ""
        if not data.get("has_more"):
            return mapping


async def _fill_table(client: httpx.AsyncClient, token: str, document_id: str, table_id: str,
                      rows: list[list[list[dict[str, Any]]]], columns: int) -> None:
    cells = [cell.get("block_id") for cell in await _get_children(client, token, document_id, table_id)
             if cell.get("block_type") == 32]
    if len(cells) < len(rows) * columns:
        raise FeishuDocError("表格单元格数量不符")
    text_ids = await _text_block_ids(client, token, document_id)
    for row in range(len(rows)):
        for column in range(columns):
            text_id = text_ids.get(cells[row * columns + column])
            if not text_id:
                raise FeishuDocError("表格单元格缺少文本块")
            response = await _request(
                client, "PATCH",
                f"{FEISHU_API}/docx/v1/documents/{document_id}/blocks/{text_id}",
                headers={"Authorization": f"Bearer {token}"},
                json={"update_text_elements": {"elements": rows[row][column]}},
            )
            _check(_json(response))


async def _share_public(client: httpx.AsyncClient, token: str, document_id: str) -> None:
    response = await _request(
        client, "PATCH",
        f"{FEISHU_API}/drive/v2/permissions/{document_id}/public",
        params={"type": "docx"},
        headers={"Authorization": f"Bearer {token}"},
        json={"link_share_entity": "anyone_readable"},
    )
    _check(_json(response))


async def create_report_document(
    *,
    title: str,
    callout: list[list[dict[str, Any]]],
    sections: list[dict[str, Any]],
    footer: str,
    empty_text: str,
    config: FeishuDocConfig,
    proxy: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """研报式文档：浅蓝概览框 + 分区（标题/表格/段落）+ 脚注，互联网公开可读。

    sections 每项：{"heading": str, "table": {"rows": [[elements...]], "widths": [px]}?, "paragraphs": [str]?}
    table.rows 首行为表头（调用方负责加粗）。
    """
    if transport is None and proxy:
        transport = httpx.AsyncHTTPTransport(proxy=proxy)
    async with httpx.AsyncClient(timeout=30, transport=transport) as client:
        token = await _tenant_token(client, config)
        document_id = await _create_document(client, token, config, title)
        created = await _append_blocks(client, token, document_id, [_overview_callout()])
        callout_id = created[0].get("block_id") if created else ""
        if callout_id:
            await _append_blocks(client, token, document_id, [
                {"block_type": 2, "text": {"elements": elements, "style": {}}} for elements in callout
            ], parent_id=callout_id)
        index = 1
        if not sections:
            await _append_blocks(client, token, document_id, [_text_block(empty_text)], start=index)
            index += 1
        for section in sections:
            if section.get("heading"):
                await _append_blocks(client, token, document_id, [_heading_block(2, section["heading"])], start=index)
                index += 1
            table = section.get("table")
            if table:
                rows = table["rows"]
                created = await _append_blocks(
                    client, token, document_id,
                    [_table_block(len(rows), len(rows[0]), table["widths"])], start=index,
                )
                index += 1
                table_id = created[0].get("block_id") if created else ""
                if not table_id:
                    raise FeishuDocError("飞书未返回表格 block_id")
                await _fill_table(client, token, document_id, table_id, rows, len(rows[0]))
            paragraphs = section.get("paragraphs") or []
            if paragraphs:
                await _append_blocks(client, token, document_id, [_text_block(text) for text in paragraphs], start=index)
                index += len(paragraphs)
        await _append_blocks(client, token, document_id, [
            {"block_type": 22, "divider": {}},
            _text_block(footer, italic=True, color=7),
        ], start=index)
        await _share_public(client, token, document_id)
    return DOC_URL.format(document_id=document_id)


async def create_digest_document(
    digest: dict[str, Any],
    *,
    config: FeishuDocConfig,
    proxy: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """新建一篇「公告摘要」文档并开放互联网链接阅读，返回文档地址。"""
    return await create_report_document(
        title="公告摘要 %s" % str(digest.get("generated_at", ""))[:10],
        callout=[block["text"]["elements"] for block in overview_blocks(digest)],
        sections=[
            {"heading": outline["heading"], "table": {"rows": outline["rows"], "widths": TABLE_WIDTHS}}
            for outline in digest_outline(digest)
        ],
        footer="PanWatch 自动生成 · 本摘要仅整理公开公告信息，不构成投资建议。",
        empty_text="该时间段内没有需要关注的公告。",
        config=config,
        proxy=proxy,
        transport=transport,
    )
