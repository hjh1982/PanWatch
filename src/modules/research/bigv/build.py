"""Import BigV corpus and build the TF-IDF search index."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from . import parse
from .config import corpus_dir, get_bigv_dir, load_config, posts_file, search_index_file
from .search import build_records, save_index

CONFIG_KEYS = ("uids", "framework_queries", "retrieval", "quality")


def import_from_source(source: Path, base_dir: Path) -> int:
    source = source.expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"语料源目录不存在: {source}")
    corpus_src = source / "data"
    if not corpus_src.is_dir():
        raise FileNotFoundError(f"未找到语料目录: {corpus_src}")

    md_files = sorted(corpus_src.glob("xueqiu_*.md"))
    if not md_files:
        raise FileNotFoundError(f"未找到语料文件: {corpus_src / 'xueqiu_*.md'}")

    base_dir.mkdir(parents=True, exist_ok=True)
    dest = corpus_dir(load_config(base_dir), base_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for md in md_files:
        shutil.copy2(md, dest / md.name)

    source_config = source / "config.json"
    override = {}
    if source_config.exists():
        with open(source_config, encoding="utf-8") as f:
            raw = json.load(f)
        override = {key: raw[key] for key in CONFIG_KEYS if key in raw}
    override.update({
        "corpus_dir": "corpus",
        "corpus_glob": "xueqiu_*.md",
        "posts_file": "posts.jsonl",
        "search_index_file": "search_index.pkl",
        "output_dir": "output",
    })
    with open(base_dir / "config.json", "w", encoding="utf-8") as f:
        json.dump(override, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"[INFO] 已导入 {len(md_files)} 个语料文件 → {dest}")
    return len(md_files)


def build_index(base_dir: Path) -> int:
    cfg = load_config(base_dir)
    pf = posts_file(cfg, base_dir)
    if not pf.exists():
        raise FileNotFoundError(f"posts.jsonl 不存在: {pf}，请先解析语料")

    posts = []
    with open(pf, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                posts.append(json.loads(line))
    if not posts:
        raise ValueError("posts.jsonl 为空，请先解析语料")

    records = build_records(posts)
    out = search_index_file(cfg, base_dir)
    save_index(records, out)
    print(f"[DONE] 构建索引: {len(posts)} 帖 → {len(records)} chunks → {out}")
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="导入雪球大V语料并构建检索索引")
    parser.add_argument("--source", type=str, default=None, help="源目录（含 config.json 和 data/xueqiu_*.md）")
    parser.add_argument("--rebuild", action="store_true", help="重建 posts.jsonl 与索引")
    parser.add_argument("--index-only", action="store_true", help="只重建检索索引")
    args = parser.parse_args()

    base_dir = get_bigv_dir()
    if args.source:
        import_from_source(Path(args.source), base_dir)
    if not args.index_only:
        parse.run(rebuild=True if args.rebuild else False, base_dir=base_dir)
    build_index(base_dir)


if __name__ == "__main__":
    main()
