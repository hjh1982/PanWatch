"""MCP exposure tests for BigV read-only tools."""

from __future__ import annotations

import json

from test_mcp_server import _create_pat, _rpc, client_and_session  # noqa: F401


def _call(client, token, name, arguments=None):
    return client.post(
        "/mcp",
        json=_rpc("tools/call", {"name": name, "arguments": arguments or {}}),
        headers={"Authorization": f"Bearer {token}"},
    )


def test_bigv_tools_exposed_over_mcp(client_and_session, monkeypatch):
    client, _TestSession = client_and_session
    token = _create_pat(client, name="bigv-reader")

    tools = client.post(
        "/mcp",
        json=_rpc("tools/list", {}),
        headers={"Authorization": f"Bearer {token}"},
    ).json()["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert {"search_bigv_posts", "get_bigv_framework"} <= names

    from src.modules.research.bigv import service as bigv_service

    def fake_search(question, uids=None, top_k=8, stock=None):
        return {
            "query": question,
            "stock": "",
            "uids": ["1001"],
            "count": 1,
            "external_data": True,
            "disclaimer": "仅供参考",
            "items": [{
                "uid": "1001",
                "author_name": "价值老王",
                "post_id": "9001",
                "date": "2026-01-02 10:00:00",
                "likes": 300,
                "quality_score": 12.0,
                "score": 0.8,
                "chunk_index": 0,
                "source_file": "xueqiu_1001.md",
                "text": "买股票最重要的是估值和安全边际。",
            }],
        }

    monkeypatch.setattr(bigv_service, "search_posts", fake_search)
    monkeypatch.setattr(
        bigv_service,
        "get_framework",
        lambda uid=None: {
            "uid": "1001",
            "author_name": "价值老王",
            "content": "## 核心原则\n\n安全边际",
            "updated_at": "2026-01-05T00:00:00+00:00",
            "external_data": True,
            "disclaimer": "仅供参考",
        },
    )

    resp = _call(client, token, "search_bigv_posts", {"question": "估值", "top_k": 3})
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"].split("\n", 1)[1])
    assert payload["items"][0]["author_name"] == "价值老王"
    assert payload["items"][0]["post_id"] == "9001"

    resp = _call(client, token, "get_bigv_framework", {"uid": "1001"})
    result = resp.json()["result"]
    assert result["isError"] is False
    framework = json.loads(result["content"][0]["text"].split("\n", 1)[1])
    assert "安全边际" in framework["content"]

    monkeypatch.setattr(
        bigv_service,
        "get_framework",
        lambda uid=None: {
            "uid": "1001",
            "author_name": "价值老王",
            "has_framework": False,
            "content": "",
            "updated_at": None,
            "message": "尚未生成 1001(价值老王) 的投资框架摘要，可先用 search_bigv_posts 检索其历史发言。",
        },
    )
    resp = _call(client, token, "get_bigv_framework", {"uid": "价值老王"})
    result = resp.json()["result"]
    assert result["isError"] is False
    assert "尚未生成" in result["content"][0]["text"]


def test_mcp_bigv_tools_surface_index_missing_as_tool_error(client_and_session, monkeypatch):
    client, _TestSession = client_and_session
    token = _create_pat(client, name="bigv-no-index")

    from src.modules.research.bigv import service as bigv_service

    def missing(*_args, **_kwargs):
        raise FileNotFoundError("no index")

    monkeypatch.setattr(bigv_service, "search_posts", missing)

    resp = _call(client, token, "search_bigv_posts", {"question": "估值"})
    result = resp.json()["result"]
    assert result["isError"] is True
    assert "索引" in result["content"][0]["text"]
