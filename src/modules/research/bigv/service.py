"""Read-only BigV corpus service shared by assistant and MCP tools."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import framework_dir, load_config, posts_file, search_index_file
from .search import load_index, search

_INDEX_CACHE: dict[str, tuple[float, dict]] = {}
_INDEX_LOCK = threading.Lock()


def _authors(cfg: dict) -> dict[str, dict]:
    return cfg.get("uids", {})


def _author_name(cfg: dict, uid: str) -> str:
    return str(_authors(cfg).get(uid, {}).get("name") or uid)


def _framework_path(cfg: dict, uid: str) -> Optional[Path]:
    out_dir = framework_dir(cfg)
    if not out_dir.exists():
        return None
    matches = sorted(out_dir.glob(f"framework_{uid}_*.md"))
    return matches[0] if matches else None


def _cached_index(path: Path) -> dict:
    mtime = path.stat().st_mtime
    key = str(path)
    with _INDEX_LOCK:
        cached = _INDEX_CACHE.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
    data = load_index(path)
    with _INDEX_LOCK:
        _INDEX_CACHE[key] = (mtime, data)
    return data


def reset_cache() -> None:
    with _INDEX_LOCK:
        _INDEX_CACHE.clear()


def list_authors(cfg: Optional[dict] = None) -> list[dict]:
    cfg = cfg or load_config()
    items = []
    for uid, info in _authors(cfg).items():
        framework = _framework_path(cfg, uid)
        items.append({
            "uid": uid,
            "name": info.get("name", uid),
            "enabled": bool(info.get("enabled", True)),
            "has_framework": framework is not None,
        })
    return items


def corpus_status(cfg: Optional[dict] = None) -> dict:
    cfg = cfg or load_config()
    idx_path = search_index_file(cfg)
    posts_path = posts_file(cfg)
    posts_count = None
    if posts_path.exists():
        posts_count = 0
        with open(posts_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    posts_count += 1
    return {
        "data_dir": str(search_index_file(cfg).parent),
        "index_exists": idx_path.exists(),
        "index_updated_at": datetime.fromtimestamp(idx_path.stat().st_mtime, tz=timezone.utc).isoformat() if idx_path.exists() else None,
        "posts_exists": posts_path.exists(),
        "posts_count": posts_count,
        "authors": list_authors(cfg),
    }


def _resolve_author(token: str, cfg: dict) -> str:
    token = str(token or "").strip()
    known = _authors(cfg)
    if token in known:
        return token
    name_to_uid = {
        str(info.get("name") or ""): uid
        for uid, info in known.items()
        if info.get("name")
    }
    if token in name_to_uid:
        return name_to_uid[token]
    names = "、".join(f"{info.get('name', uid)}({uid})" for uid, info in known.items())
    raise ValueError(f"未知大V: {token}；可用: {names}")


def _normalize_uids(uids, cfg: dict) -> Optional[list[str]]:
    if uids is None:
        return [uid for uid, info in _authors(cfg).items() if info.get("enabled", True)]
    if isinstance(uids, str):
        raw = [item.strip() for item in uids.split(",") if item.strip()]
    elif isinstance(uids, (list, tuple)):
        raw = [str(item).strip() for item in uids if str(item).strip()]
    else:
        raise ValueError("uids 必须是 UID/名称字符串或字符串数组")
    if not raw:
        return None
    return [_resolve_author(token, cfg) for token in raw]


def search_posts(
    question: str = "",
    uids=None,
    top_k: int = 8,
    stock: Optional[str] = None,
    cfg: Optional[dict] = None,
) -> dict:
    cfg = cfg or load_config()
    question = str(question or "").strip()
    stock = str(stock or "").strip()
    if not question and not stock:
        raise ValueError("请提供要检索的问题或股票名")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 12:
        raise ValueError("top_k 必须为 1–12 整数")

    if stock and question:
        query = f"{stock} {question}"
    elif stock:
        query = f"{stock} 估值 逻辑"
    else:
        query = question

    filter_uids = _normalize_uids(uids, cfg)
    idx_path = search_index_file(cfg)
    if not idx_path.exists():
        raise FileNotFoundError(
            f"检索索引不存在: {idx_path}，请先运行 python -m src.modules.research.bigv.build --rebuild"
        )
    index_data = _cached_index(idx_path)
    contexts = search(query, uids=filter_uids, top_k=top_k, cfg=cfg, index_data=index_data)

    items = []
    for ctx in contexts:
        meta = ctx["metadata"]
        items.append({
            "uid": meta["uid"],
            "author_name": _author_name(cfg, meta["uid"]),
            "post_id": meta["post_id"],
            "date": meta.get("datetime", ""),
            "likes": int(meta.get("likes", 0)),
            "quality_score": float(meta.get("quality_score", 0)),
            "score": round(float(ctx.get("score", 0)), 4),
            "chunk_index": int(meta.get("chunk_index", 0)),
            "source_file": meta.get("source_file", ""),
            "text": ctx["document"],
        })
    return {
        "query": query,
        "stock": stock,
        "uids": filter_uids or [],
        "count": len(items),
        "items": items,
        "external_data": True,
        "disclaimer": "大V历史发言仅作方法论与思维框架参考，不构成买卖建议。",
    }


def get_framework(uid: Optional[str] = None, cfg: Optional[dict] = None) -> dict:
    cfg = cfg or load_config()
    if uid is None or not str(uid).strip():
        return {"authors": list_authors(cfg)}
    uid = _resolve_author(uid, cfg)
    path = _framework_path(cfg, uid)
    base = {
        "uid": uid,
        "author_name": _author_name(cfg, uid),
        "external_data": True,
        "disclaimer": "框架摘要由历史发言归纳，仅作方法论参考，不构成买卖建议。",
    }
    if path is None:
        author_name = _author_name(cfg, uid)
        return {
            **base,
            "has_framework": False,
            "content": "",
            "updated_at": None,
            "message": (
                f"尚未生成 {uid}({author_name}) 的投资框架摘要，"
                f"可先用 search_bigv_posts 检索其历史发言，"
                f"或运行 python -m src.modules.research.bigv.framework --uid {uid}"
            ),
        }
    return {
        **base,
        "has_framework": True,
        "content": path.read_text(encoding="utf-8"),
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
    }
