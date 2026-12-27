"""BigV corpus paths and configuration."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from src.platform.runtime.paths import get_data_dir

DEFAULT_CONFIG: dict = {
    "corpus_dir": "corpus",
    "corpus_glob": "xueqiu_*.md",
    "posts_file": "posts.jsonl",
    "search_index_file": "search_index.pkl",
    "output_dir": "output",
    "framework_queries": [
        "估值原则 便宜 安全边际 PE PB",
        "仓位管理 满仓 空仓 持有 分散",
        "风险提示 泡沫 贵 高估",
        "选股标准 好公司 护城河",
        "心态 长期 耐心 纪律",
    ],
    "uids": {
        "4111857140": {"name": "山行", "enabled": True},
        "2799158966": {"name": "单缥烟", "enabled": True},
        "8790885129": {"name": "超级鹿鼎公", "enabled": True},
        "9650668145": {"name": "管我财", "enabled": False},
    },
    "retrieval": {"method": "tfidf", "top_k_candidates": 30},
    "quality": {"min_chars": 150, "boost_likes_threshold": 100},
}


def get_bigv_dir() -> Path:
    configured = os.environ.get("PANWATCH_BIGV_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return (get_data_dir() / "bigv").resolve()


def load_config(base_dir: Path | None = None) -> dict:
    base = (base_dir or get_bigv_dir()).resolve()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    path = base / "config.json"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            override = json.load(f)
        for key, value in override.items():
            if key in {"retrieval", "quality"} and isinstance(value, dict):
                cfg.setdefault(key, {}).update(value)
            elif key == "uids" and isinstance(value, dict):
                cfg["uids"] = value
            elif key in {"framework_queries", "corpus_dir", "corpus_glob", "posts_file", "search_index_file", "output_dir"}:
                cfg[key] = value
    return cfg


def _resolve(base: Path, relative: str) -> Path:
    path = Path(relative)
    return path if path.is_absolute() else (base / path).resolve()


def corpus_dir(cfg: dict, base_dir: Path | None = None) -> Path:
    return _resolve((base_dir or get_bigv_dir()).resolve(), cfg.get("corpus_dir", "corpus"))


def posts_file(cfg: dict, base_dir: Path | None = None) -> Path:
    return _resolve((base_dir or get_bigv_dir()).resolve(), cfg.get("posts_file", "posts.jsonl"))


def search_index_file(cfg: dict, base_dir: Path | None = None) -> Path:
    return _resolve((base_dir or get_bigv_dir()).resolve(), cfg.get("search_index_file", "search_index.pkl"))


def framework_dir(cfg: dict, base_dir: Path | None = None) -> Path:
    return _resolve((base_dir or get_bigv_dir()).resolve(), cfg.get("output_dir", "output"))
