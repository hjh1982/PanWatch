"""Assistant BigV tool registration and result contract tests."""

from __future__ import annotations

import asyncio

from pan_agent import ModelMessage, ReadOnlyToolPolicy, RunRequest, ToolExposure
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import src.modules.assistant.bigv_tools as bigv_tools
import src.modules.assistant.tools as assistant_tools
from src.modules.assistant.tool_descriptors import PANWATCH_TOOL_DESCRIPTORS
from src.platform.persistence.database import Base


def _session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def _request() -> RunRequest:
    return RunRequest(
        run_id="bigv-tools-test", messages=[ModelMessage(role="user", content="大V怎么看估值")]
    )


def test_bigv_tools_are_deferred_and_described():
    engine, session = _session()
    try:
        registry = assistant_tools.build_panwatch_tool_registry(session)
        assert registry.get("search_bigv_posts").spec.exposure is ToolExposure.DEFERRED
        assert registry.get("get_bigv_framework").spec.exposure is ToolExposure.DEFERRED
        visible = {t.name for t in registry.model_tools(_request(), ReadOnlyToolPolicy())}
        assert "search_bigv_posts" not in visible
        loaded = registry.model_tools(
            _request(), ReadOnlyToolPolicy(), names=["search_bigv_posts"], include_deferred=True
        )
        assert loaded[0].name == "search_bigv_posts"
    finally:
        session.close()
        engine.dispose()

    descriptor_names = {d.tool_name for d in PANWATCH_TOOL_DESCRIPTORS}
    assert {"search_bigv_posts", "get_bigv_framework"} <= descriptor_names


def test_search_bigv_posts_tool_returns_excerpts_and_sources(monkeypatch):
    engine, session = _session()
    captured = {}

    def fake_search(question, uids=None, top_k=8, stock=None):
        captured.update(question=question, uids=uids, top_k=top_k, stock=stock)
        return {
            "query": "估值 安全边际",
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

    monkeypatch.setattr(bigv_tools.bigv_service, "search_posts", fake_search)
    try:
        registry = assistant_tools.build_panwatch_tool_registry(session)
        result = asyncio.run(registry.execute(
            "search_bigv_posts",
            _request(),
            {"question": "估值 安全边际", "uids": ["1001"], "top_k": 3},
        ))
        assert result.ok is True
        assert result.data["items"][0]["post_id"] == "9001"
        assert "不构成买卖建议" in result.summary
        assert result.sources[0].name == "雪球 @价值老王 2026-01-02 10:00:00 #9001"
        assert captured == {"question": "估值 安全边际", "uids": ["1001"], "top_k": 3, "stock": None}
    finally:
        session.close()
        engine.dispose()


def test_bigv_tools_validate_arguments_and_degrade(monkeypatch):
    engine, session = _session()
    try:
        registry = assistant_tools.build_panwatch_tool_registry(session)
        missing_query = asyncio.run(registry.execute("search_bigv_posts", _request(), {}))
        assert not missing_query.ok and missing_query.error_code == "bigv_query_required"

        bad_top_k = asyncio.run(registry.execute(
            "search_bigv_posts", _request(), {"question": "估值", "top_k": 99}
        ))
        assert not bad_top_k.ok and bad_top_k.error_code == "bigv_top_k_invalid"

        def missing_index(*_args, **_kwargs):
            raise FileNotFoundError("no index")

        monkeypatch.setattr(bigv_tools.bigv_service, "search_posts", missing_index)
        unavailable = asyncio.run(registry.execute(
            "search_bigv_posts", _request(), {"question": "估值"}
        ))
        assert not unavailable.ok and unavailable.error_code == "bigv_index_missing"

        monkeypatch.setattr(
            bigv_tools.bigv_service,
            "get_framework",
            lambda uid=None: {
                "authors": [
                    {"uid": "1001", "name": "价值老王", "enabled": True, "has_framework": False}
                ]
            },
        )
        listing = asyncio.run(registry.execute("get_bigv_framework", _request(), {}))
        assert listing.ok is True
        assert "价值老王(1001)" in listing.summary and "未生成" in listing.summary

        monkeypatch.setattr(
            bigv_tools.bigv_service,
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
        missing_framework = asyncio.run(registry.execute(
            "get_bigv_framework", _request(), {"uid": "价值老王"}
        ))
        assert missing_framework.ok is True
        assert "尚未生成" in missing_framework.summary
        assert missing_framework.data["has_framework"] is False
    finally:
        session.close()
        engine.dispose()
