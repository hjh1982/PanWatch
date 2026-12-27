"""TF-IDF retrieval index for BigV posts (scikit-learn, no embedding API)."""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Optional

from .config import load_config, search_index_file

CHUNK_MAX = 1500


def chunk_text(content: str, max_len: int = CHUNK_MAX) -> list[str]:
    if len(content) <= max_len:
        return [content]
    chunks = []
    buf = []
    size = 0
    for para in content.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        if size + len(para) + 2 > max_len and buf:
            chunks.append("\n\n".join(buf))
            buf = [para]
            size = len(para)
        else:
            buf.append(para)
            size += len(para) + 2
    if buf:
        chunks.append("\n\n".join(buf))
    return chunks or [content[:max_len]]


def build_records(posts: list[dict]) -> list[dict]:
    records = []
    for post in posts:
        uid = post["uid"]
        post_id = post["post_id"]
        for chunk_index, chunk in enumerate(chunk_text(post["content"])):
            records.append({
                "chunk_id": f"{uid}_{post_id}_{chunk_index}",
                "document": chunk,
                "metadata": {
                    "uid": uid,
                    "post_id": post_id,
                    "datetime": post.get("datetime", ""),
                    "quality_score": float(post.get("quality_score", 0)),
                    "likes": int(post.get("likes", 0)),
                    "char_count": int(post.get("char_count", 0)),
                    "chunk_index": chunk_index,
                    "source_file": post.get("source_file", ""),
                },
            })
    return records


def save_index(records: list[dict], path: Path) -> None:
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError as exc:
        raise RuntimeError(
            "缺少 scikit-learn 依赖，请安装 requirements-runtime.txt 中的 scikit-learn"
        ) from exc

    documents = [record["document"] for record in records]
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), max_features=80000)
    matrix = vectorizer.fit_transform(documents)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump({"vectorizer": vectorizer, "matrix": matrix, "records": records}, f)


def load_index(path: Optional[Path] = None) -> dict:
    resolved = path or search_index_file(load_config())
    if not resolved.exists():
        raise FileNotFoundError(
            f"检索索引不存在: {resolved}，请先运行 python -m src.modules.research.bigv.build --rebuild"
        )
    try:
        with open(resolved, "rb") as f:
            return pickle.load(f)
    except ImportError as exc:
        raise RuntimeError(
            "缺少 scikit-learn 依赖，无法加载检索索引，请安装 requirements-runtime.txt 中的 scikit-learn"
        ) from exc


def search(question: str, uids: Optional[list[str]] = None, top_k: int = 8, cfg: Optional[dict] = None, index_data: Optional[dict] = None) -> list[dict]:
    cfg = cfg or load_config()
    data = index_data or load_index()
    vectorizer = data["vectorizer"]
    matrix = data["matrix"]
    records = data["records"]

    query_vector = vectorizer.transform([question])
    scores = (matrix @ query_vector.T).toarray().ravel()

    candidates = cfg.get("retrieval", {}).get("top_k_candidates", 30)
    ranked_idx = scores.argsort()[::-1]

    items = []
    for idx in ranked_idx:
        if scores[idx] <= 0:
            break
        record = records[idx]
        meta = record["metadata"]
        if uids and meta["uid"] not in uids:
            continue
        quality = float(meta.get("quality_score", 0))
        combined = float(scores[idx]) * 0.65 + min(quality / 100.0, 1.0) * 0.35
        items.append({
            "document": record["document"],
            "metadata": meta,
            "score": combined,
        })
        if len(items) >= candidates:
            break

    items.sort(key=lambda item: item["score"], reverse=True)
    return items[:top_k]
