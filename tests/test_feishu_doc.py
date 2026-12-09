"""飞书云文档：分区表格、单元格写入、接口调用顺序与失败处理。"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from src.modules.research.announcements import feishu_doc
from src.modules.research.announcements.feishu_doc import FeishuDocConfig, FeishuDocError


def _digest(items=None):
    return {
        "generated_at": "2026-12-08T11:00:00+00:00",
        "days": 1,
        "total": 3,
        "important": 1,
        "routine": 0,
        "shown": 2,
        "sections": [
            {
                "key": "holdings",
                "title": "持仓公告",
                "items": items
                or [
                    {
                        "display": "浦发银行(600000)",
                        "title": "关于股东增持公司股份的公告",
                        "importance": 3,
                        "importance_label": "重大",
                        "url": "https://data.eastmoney.com/notices/detail/600000/AN1.html",
                        "summary": "股东计划增持",
                    },
                    {
                        "display": "平安银行(000001)",
                        "title": "例行事项",
                        "importance": 1,
                        "importance_label": "一般",
                        "url": "",
                        "summary": "",
                    },
                ],
            }
        ],
    }


def _transport(record, *, token_error=False, permission_error=False, throttle_patch=False):
    tables = {}
    state = {"patch_attempts": 0}

    async def handler(request: httpx.Request):
        record.append(request)
        path = request.url.path
        if path.endswith("/tenant_access_token/internal"):
            if token_error:
                return httpx.Response(200, json={"code": 10014, "msg": "app secret invalid"})
            return httpx.Response(200, json={"code": 0, "tenant_access_token": "t-1"})
        if path == "/open-apis/docx/v1/documents":
            return httpx.Response(200, json={"code": 0, "data": {"document": {"document_id": "doxcn1"}}})
        if request.method == "POST" and path.endswith("/children"):
            children = json.loads(request.content).get("children") or []
            if any(block.get("block_type") == 31 for block in children):
                table_id = "tbl%d" % (len(tables) + 1)
                tables[table_id] = children[0]["table"]["property"]
                return httpx.Response(200, json={"code": 0, "data": {"children": [
                    {"block_id": table_id, "block_type": 31},
                ]}})
            return httpx.Response(200, json={"code": 0, "data": {"children": [
                {"block_id": "blk%d" % len(record), "block_type": block.get("block_type")} for block in children
            ]}})
        if request.method == "GET" and path.endswith("/blocks"):
            items = [
                {"block_id": "%s-r%dc%d-t" % (table_id, row, column), "block_type": 2,
                 "parent_id": "%s-r%dc%d" % (table_id, row, column)}
                for table_id, prop in tables.items()
                for row in range(prop["row_size"])
                for column in range(prop["column_size"])
            ]
            return httpx.Response(200, json={"code": 0, "data": {"items": items, "has_more": False}})
        if request.method == "GET" and "/blocks/" in path and path.endswith("/children"):
            block_id = path.split("/blocks/")[1].split("/")[0]
            prop = tables.get(block_id)
            if prop:
                cells = [
                    {"block_id": "%s-r%dc%d" % (block_id, row, column), "block_type": 32}
                    for row in range(prop["row_size"])
                    for column in range(prop["column_size"])
                ]
                return httpx.Response(200, json={"code": 0, "data": {"items": cells, "has_more": False}})
            return httpx.Response(200, json={"code": 0, "data": {"items": [], "has_more": False}})
        if request.method == "PATCH" and "/blocks/" in path:
            state["patch_attempts"] += 1
            if throttle_patch and state["patch_attempts"] == 1:
                return httpx.Response(429)
            return httpx.Response(200, json={"code": 0, "data": {}})
        if "/permissions/" in path:
            if permission_error:
                return httpx.Response(200, json={"code": 1063002, "msg": "permission denied"})
            return httpx.Response(200, json={"code": 0, "data": {}})
        return httpx.Response(404, json={"code": -1, "msg": "unexpected"})

    return httpx.MockTransport(handler)


def _patched_cells(record):
    return {
        request.url.path.split("/blocks/")[1].split("/")[0]: json.loads(request.content)["update_text_elements"]["elements"]
        for request in record
        if request.method == "PATCH" and "/blocks/" in request.url.path
    }


def test_digest_outline_renders_section_tables():
    outline = feishu_doc.digest_outline(_digest())
    assert len(outline) == 1
    section = outline[0]
    assert section["heading"] == "持仓公告（2）"
    rows = section["rows"]
    assert len(rows) == 3
    assert [cell[0]["text_run"]["content"] for cell in rows[0]] == ["公司", "公告"]
    assert all(cell[0]["text_run"]["text_element_style"]["bold"] for cell in rows[0])

    first = json.dumps(rows[1], ensure_ascii=False)
    assert "浦发银行(600000)" in first and "[重大]" in first
    assert '"text_color": 1' in first  # 重要标签标红
    title_run = rows[1][1][0]["text_run"]
    assert title_run["content"] == "关于股东增持公司股份的公告"
    assert title_run["text_element_style"]["link"]["url"].startswith("https%3A%2F%2Fdata.eastmoney.com")
    assert rows[1][1][1]["text_run"]["content"] == " [重大]"

    second = json.dumps(rows[2], ensure_ascii=False)
    assert "一般" not in second  # 一级公告不显示标签
    assert "text_element_style" not in rows[2][1][0]["text_run"]  # 无链接不加样式

    overview = feishu_doc.overview_blocks(_digest())
    text = json.dumps(overview, ensure_ascii=False)
    assert "市场公告速览" in text and "重要 1 条" in text and '"text_color": 1' in text
    callout = feishu_doc._overview_callout()
    assert callout["block_type"] == 19
    assert callout["callout"] == {"background_color": 5, "emoji_id": "bar_chart"}


def test_create_document_builds_heading_and_table():
    record = []
    url = asyncio.run(
        feishu_doc.create_digest_document(
            _digest(),
            config=FeishuDocConfig("cli_x", "secret", "fld1"),
            transport=_transport(record),
        )
    )
    assert url == "https://feishu.cn/docx/doxcn1"

    posts = [request for request in record if request.method == "POST" and request.url.path.endswith("/children")]
    bodies = [json.loads(request.content) for request in posts]
    assert bodies[0]["children"][0]["block_type"] == 19  # 顶部概览 callout

    heading = next(body for body in bodies if body["children"][0].get("block_type") == 4)
    assert heading["index"] == 1
    heading_dump = json.dumps(heading, ensure_ascii=False)
    assert "持仓公告（2）" in heading_dump

    table = next(body for body in bodies if body["children"][0].get("block_type") == 31)
    assert table["index"] == 2
    prop = table["children"][0]["table"]["property"]
    assert prop == {"row_size": 3, "column_size": 2, "column_width": [150, 550], "header_row": True}

    cells = _patched_cells(record)
    assert len(cells) == 6
    assert cells["tbl1-r0c0-t"][0]["text_run"]["content"] == "公司"
    assert cells["tbl1-r0c1-t"][0]["text_run"]["content"] == "公告"
    assert cells["tbl1-r1c0-t"][0]["text_run"]["content"] == "浦发银行(600000)"
    link = cells["tbl1-r1c1-t"][0]["text_run"]["text_element_style"]["link"]["url"]
    assert link.startswith("https%3A%2F%2Fdata.eastmoney.com")
    assert cells["tbl1-r2c1-t"][0]["text_run"]["content"] == "例行事项"

    footer = next(body for body in bodies if body["index"] == 3)
    assert footer["children"][0]["block_type"] == 22
    assert footer["children"][1]["block_type"] == 2

    assert record[-1].url.path == "/open-apis/drive/v2/permissions/doxcn1/public"
    assert record[-1].method == "PATCH"
    assert json.loads(record[-1].content) == {"link_share_entity": "anyone_readable"}


def test_empty_digest_skips_tables():
    record = []
    digest = _digest()
    digest["sections"] = []
    asyncio.run(
        feishu_doc.create_digest_document(
            digest, config=FeishuDocConfig("cli_x", "secret"), transport=_transport(record)
        )
    )
    assert not [request for request in record if request.method == "GET"]
    bodies = [json.loads(request.content) for request in record if request.method == "POST" and request.url.path.endswith("/children")]
    assert not any(body["children"][0].get("block_type") == 31 for body in bodies)
    empty = next(body for body in bodies if body["children"][0].get("block_type") == 2 and body["index"] == 1)
    assert "没有需要关注" in json.dumps(empty, ensure_ascii=False)
    footer = next(body for body in bodies if body["index"] == 2)
    assert footer["children"][0]["block_type"] == 22


def test_rate_limited_patch_is_retried():
    record = []
    url = asyncio.run(
        feishu_doc.create_digest_document(
            _digest(), config=FeishuDocConfig("cli_x", "secret"), transport=_transport(record, throttle_patch=True)
        )
    )
    assert url == "https://feishu.cn/docx/doxcn1"
    assert [request for request in record if request.method == "PATCH" and "/blocks/" in request.url.path]


def test_api_errors_raise():
    record = []
    with pytest.raises(FeishuDocError, match="10014"):
        asyncio.run(
            feishu_doc.create_digest_document(
                _digest(), config=FeishuDocConfig("cli_x", "bad"), transport=_transport(record, token_error=True)
            )
        )
    record = []
    with pytest.raises(FeishuDocError, match="1063002"):
        asyncio.run(
            feishu_doc.create_digest_document(
                _digest(), config=FeishuDocConfig("cli_x", "secret"), transport=_transport(record, permission_error=True)
            )
        )
