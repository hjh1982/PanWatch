"""Parse Xueqiu corpus Markdown into posts.jsonl."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .config import corpus_dir, load_config, posts_file

POST_HEADER = re.compile(r"^### #(\d+)\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*$", re.M)
UID_HEADER = re.compile(r"- \*\*用户ID\*\*:\s*(\d+)")
UID_FILENAME = re.compile(r"xueqiu_(\d+)\.md$")
STOCK_PATTERN = re.compile(r"\$([^(]+)\(([^)]+)\)\$")
POST_ID = re.compile(r"`id:(\d+)`")


def _parse_stats(block: str) -> tuple[int, int, int]:
    retweets = replies = likes = 0
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("转发:") and not line.startswith("评论:") and not line.startswith("赞:"):
            continue
        m_rt = re.search(r"转发:(\d+)", line)
        m_rp = re.search(r"评论:(\d+)", line)
        m_lk = re.search(r"赞:(\d+)", line)
        if m_rt:
            retweets = int(m_rt.group(1))
        if m_rp:
            replies = int(m_rp.group(1))
        if m_lk:
            likes = int(m_lk.group(1))
    return retweets, replies, likes


def _extract_stocks(text: str) -> list[dict]:
    stocks = []
    seen = set()
    for name, code in STOCK_PATTERN.findall(text):
        key = (name.strip(), code.strip())
        if key not in seen:
            seen.add(key)
            stocks.append({"name": key[0], "code": key[1]})
    return stocks


def _quality_score(char_count: int, likes: int, cfg: dict) -> float:
    q = cfg.get("quality", {})
    boost = q.get("boost_likes_threshold", 100)
    score = char_count / 100.0
    if likes >= boost:
        score += likes / 50.0
    return round(score, 2)


def _passes_filter(char_count: int, likes: int, has_stock: bool, cfg: dict) -> bool:
    q = cfg.get("quality", {})
    min_chars = q.get("min_chars", 150)
    if char_count >= min_chars:
        return True
    if likes >= 200 and has_stock:
        return True
    return False


def _uid_from_file(path: Path, text: str) -> str:
    match = UID_HEADER.search(text[:500])
    if match:
        return match.group(1)
    match = UID_FILENAME.search(path.name)
    if match:
        return match.group(1)
    raise ValueError(f"无法从 {path} 解析 uid")


def parse_markdown(path: Path, cfg: dict) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return []

    uid = _uid_from_file(path, text)
    enabled = cfg.get("uids", {})
    if uid in enabled and not enabled[uid].get("enabled", True):
        return []

    parts = POST_HEADER.split(text)
    if len(parts) < 2:
        return []

    posts = []
    i = 1
    while i + 2 < len(parts):
        index = parts[i]
        dt = parts[i + 1]
        body = parts[i + 2]
        i += 3

        id_match = POST_ID.search(body)
        if not id_match:
            continue
        post_id = id_match.group(1)

        content_lines = []
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("转发:") or stripped.startswith("评论:") or stripped.startswith("赞:"):
                break
            if stripped.startswith("来自:"):
                break
            if stripped.startswith("`id:"):
                break
            if stripped == "---":
                break
            content_lines.append(line)

        content = "\n".join(content_lines).strip()
        retweets, replies, likes = _parse_stats(body)
        stocks = _extract_stocks(content)
        char_count = len(content)

        if not _passes_filter(char_count, likes, bool(stocks), cfg):
            continue

        posts.append({
            "uid": uid,
            "post_id": post_id,
            "index": int(index),
            "datetime": dt,
            "content": content,
            "likes": likes,
            "replies": replies,
            "retweets": retweets,
            "stocks": stocks,
            "char_count": char_count,
            "quality_score": _quality_score(char_count, likes, cfg),
            "source_file": path.name,
        })
    return posts


def load_existing_ids(path: Path) -> set:
    if not path.exists():
        return set()
    ids = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                ids.add(rec["post_id"])
            except (json.JSONDecodeError, KeyError):
                continue
    return ids


def run(rebuild: bool = False, incremental: bool = False, base_dir: Path | None = None) -> int:
    if not rebuild and not incremental:
        rebuild = True
    cfg = load_config(base_dir)
    out_path = posts_file(cfg, base_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    glob_pat = cfg.get("corpus_glob", "xueqiu_*.md")
    md_files = sorted(corpus_dir(cfg, base_dir).glob(glob_pat))
    if not md_files:
        raise FileNotFoundError(f"未找到语料: {corpus_dir(cfg, base_dir) / glob_pat}")

    existing_ids = set() if rebuild else load_existing_ids(out_path)
    mode = "a" if incremental and out_path.exists() and not rebuild else "w"
    if rebuild and out_path.exists():
        out_path.unlink()

    total_new = 0
    with open(out_path, mode, encoding="utf-8") as out:
        for md in md_files:
            if md.stat().st_size == 0:
                print(f"[SKIP] {md.name}: 空文件")
                continue
            posts = parse_markdown(md, cfg)
            new_posts = [p for p in posts if p["post_id"] not in existing_ids]
            for post in new_posts:
                out.write(json.dumps(post, ensure_ascii=False) + "\n")
                existing_ids.add(post["post_id"])
            total_new += len(new_posts)
            print(f"[INFO] {md.name}: 入库 {len(new_posts)} / 解析 {len(posts)} 条")

    print(f"[DONE] 新增 {total_new} 条 → {out_path}")
    return total_new
