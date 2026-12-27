"""BigV corpus parsing, indexing and retrieval service tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.modules.research.bigv import build, parse, service


def _post(index: int, dt: str, body: str, post_id: str, likes: int = 300) -> str:
    return (
        f"### #{index}  {dt}\n\n"
        f"{body}\n\n"
        f"  转发:1  评论:2  赞:{likes}  来自:雪球\n"
        f"  `id:{post_id}`\n\n"
        "---\n\n"
    )


VALUE_BODY = (
    "买股票最重要的还是估值和安全边际。便宜的时候买入，长期持有优质公司，耐心等待价值回归。"
    "如果买得太贵，就算公司不错也可能很多年不赚钱。仓位管理也很重要，尽量分散，不要满仓单押一只股票。"
    "风险提示：市场过热时要多想想估值泡沫，不要追高。"
)
DIVIDEND_BODY = (
    "我比较看重分红和现金流。持续稳定分红的好公司，长期看回报更可靠。"
    "当然也要看公司的护城河和盈利能力，不能只看股息率高低。心态上要长期主义，别被短期波动影响。"
    "遇到市场下跌时，先检查基本面有没有变化，再决定是加仓还是继续持有。"
)


def _write_corpus(base: Path, monkeypatch) -> Path:
    monkeypatch.setenv("PANWATCH_BIGV_DIR", str(base))
    service.reset_cache()
    base.mkdir(parents=True, exist_ok=True)
    (base / "corpus").mkdir(exist_ok=True)
    cfg = {
        "uids": {
            "1001": {"name": "价值老王", "enabled": True},
            "1002": {"name": "成长小李", "enabled": False},
        },
        "quality": {"min_chars": 40, "boost_likes_threshold": 100},
    }
    (base / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    (base / "corpus" / "xueqiu_1001.md").write_text(
        "# 雪球用户 1001 的动态记录\n\n- **用户ID**: 1001\n\n---\n\n"
        + _post(1, "2026-01-02 10:00:00", VALUE_BODY, "9001")
        + _post(2, "2026-01-03 11:00:00", DIVIDEND_BODY, "9002", likes=50),
        encoding="utf-8",
    )
    (base / "corpus" / "xueqiu_1002.md").write_text(
        "# 雪球用户 1002 的动态记录\n\n- **用户ID**: 1002\n\n---\n\n"
        + _post(1, "2026-01-04 09:00:00", "成长股要看行业空间和业绩增速。" * 10, "9003"),
        encoding="utf-8",
    )
    return base


def test_parse_and_search_rank_bigv_posts(tmp_path, monkeypatch):
    base = _write_corpus(tmp_path / "bigv", monkeypatch)

    total = parse.run(rebuild=True, base_dir=base)
    assert total == 2

    parse.run(base_dir=base)
    with open(base / "posts.jsonl", encoding="utf-8") as f:
        posts = [json.loads(line) for line in f if line.strip()]
    assert {p["uid"] for p in posts} == {"1001"}

    build_index = build.build_index(base)
    assert build_index >= 2

    result = service.search_posts("估值 安全边际 长期持有")
    assert result["count"] > 0
    first = result["items"][0]
    assert first["uid"] == "1001"
    assert first["author_name"] == "价值老王"
    assert first["post_id"] == "9001"
    assert first["date"] == "2026-01-02 10:00:00"
    assert first["likes"] == 300
    assert "估值" in first["text"]
    assert result["external_data"] is True
    assert all(item["uid"] == "1001" for item in result["items"])

    stock_result = service.search_posts(stock="贵州茅台")
    assert stock_result["query"] == "贵州茅台 估值 逻辑"
    assert stock_result["stock"] == "贵州茅台"

    filtered = service.search_posts("分红 现金流", uids=["1001"], top_k=1)
    assert filtered["count"] == 1
    assert filtered["uids"] == ["1001"]
    assert "分红" in filtered["items"][0]["text"]

    by_name = service.search_posts("分红 现金流", uids=["价值老王"], top_k=1)
    assert by_name["uids"] == ["1001"]
    assert by_name["items"][0]["uid"] == "1001"


def test_search_validates_arguments_and_missing_index(tmp_path, monkeypatch):
    base = _write_corpus(tmp_path / "bigv", monkeypatch)

    with pytest.raises(ValueError):
        service.search_posts("")
    with pytest.raises(ValueError):
        service.search_posts("估值", top_k=0)
    with pytest.raises(ValueError):
        service.search_posts("估值", top_k=13)

    parse.run(rebuild=True, base_dir=base)
    with pytest.raises(FileNotFoundError):
        service.search_posts("估值")

    build.build_index(base)
    with pytest.raises(ValueError):
        service.search_posts("估值", uids=["9999"])


def test_framework_listing_and_read(tmp_path, monkeypatch):
    base = _write_corpus(tmp_path / "bigv", monkeypatch)

    authors = service.get_framework()["authors"]
    assert {a["uid"] for a in authors} >= {"1001", "1002"}
    assert next(a for a in authors if a["uid"] == "1001")["has_framework"] is False

    output = base / "output"
    output.mkdir()
    (output / "framework_1001_价值老王.md").write_text("## 核心原则\n\n安全边际", encoding="utf-8")

    data = service.get_framework("1001")
    assert data["author_name"] == "价值老王"
    assert data["has_framework"] is True
    assert "安全边际" in data["content"]
    assert service.get_framework()["authors"][0]["uid"]

    by_name = service.get_framework("价值老王")
    assert by_name["uid"] == "1001"
    assert by_name["has_framework"] is True
    assert "安全边际" in by_name["content"]

    missing = service.get_framework("1002")
    assert missing["uid"] == "1002"
    assert missing["has_framework"] is False
    assert missing["content"] == ""
    assert "尚未生成" in missing["message"]
    assert service.get_framework("成长小李")["uid"] == "1002"

    with pytest.raises(ValueError):
        service.get_framework("9999")


def test_import_from_source_copies_corpus_and_config(tmp_path, monkeypatch):
    source = tmp_path / "share" / "xueqiu_rag"
    (source / "data").mkdir(parents=True)
    (source / "data" / "xueqiu_1001.md").write_text(
        "# 雪球用户 1001 的动态记录\n\n- **用户ID**: 1001\n\n---\n\n"
        + _post(1, "2026-01-02 10:00:00", VALUE_BODY, "9001"),
        encoding="utf-8",
    )
    (source / "config.json").write_text(
        json.dumps(
            {
                "uids": {"1001": {"name": "价值老王", "enabled": True}},
                "quality": {"min_chars": 40, "boost_likes_threshold": 100},
                "corpus_dir": "data",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    base = tmp_path / "bigv"
    monkeypatch.setenv("PANWATCH_BIGV_DIR", str(base))
    service.reset_cache()

    assert build.import_from_source(source, base) == 1
    cfg = json.loads((base / "config.json").read_text(encoding="utf-8"))
    assert cfg["corpus_dir"] == "corpus"
    assert cfg["uids"]["1001"]["name"] == "价值老王"
    assert (base / "corpus" / "xueqiu_1001.md").exists()

    parse.run(rebuild=True, base_dir=base)
    assert build.build_index(base) >= 1
    assert service.search_posts("估值 安全边际")["items"][0]["post_id"] == "9001"


def test_generate_framework_writes_markdown(tmp_path, monkeypatch):
    from src.modules.research.bigv import framework

    base = _write_corpus(tmp_path / "bigv", monkeypatch)
    parse.run(rebuild=True, base_dir=base)
    build.build_index(base)

    captured = {}

    def fake_chat(system: str, user: str) -> str:
        captured["system"] = system
        captured["user"] = user
        return "## 核心原则\n\n安全边际"

    path = framework.generate_framework("1001", chat_fn=fake_chat)
    assert path.exists()
    assert "安全边际" in path.read_text(encoding="utf-8")
    assert "不给具体的买卖建议" in captured["system"]
    assert "价值老王" in captured["user"]

    with pytest.raises(ValueError):
        framework.generate_framework("1002", chat_fn=fake_chat)
