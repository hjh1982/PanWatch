"""Generate per-author investment framework summaries with the default AI model."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Optional

from .config import framework_dir, load_config
from .prompts import SUMMARIZE_FRAMEWORK, SYSTEM_PROMPT, build_user_prompt
from .service import search_posts

DEFAULT_QUERIES = [
    "估值原则 便宜 安全边际 PE PB",
    "仓位管理 满仓 空仓 持有 分散",
    "风险提示 泡沫 贵 高估",
    "选股标准 好公司 护城河",
    "心态 长期 耐心 纪律",
]

MAX_CONTEXT_CHARS = 6000


def collect_contexts(uid: str, queries: list[str], top_k: int = 5, cfg: Optional[dict] = None, max_chars: int = MAX_CONTEXT_CHARS) -> list[dict]:
    cfg = cfg or load_config()
    seen = set()
    contexts = []
    total_chars = 0
    for query in queries:
        result = search_posts(query, uids=[uid], top_k=top_k, cfg=cfg)
        for item in result["items"]:
            pid = item["post_id"]
            if pid in seen:
                continue
            doc_len = len(item["text"])
            if total_chars + doc_len > max_chars:
                continue
            seen.add(pid)
            contexts.append({
                "document": item["text"],
                "metadata": {
                    "uid": item["uid"],
                    "author_name": item["author_name"],
                    "post_id": pid,
                    "datetime": item["date"],
                    "quality_score": item["quality_score"],
                },
            })
            total_chars += doc_len
    return contexts


def _default_ai_chat(system: str, user: str) -> str:
    from src.platform.ai.ai_client import AIClient
    from src.platform.persistence.database import SessionLocal
    from src.platform.persistence.models import AIModel, AIService

    db = SessionLocal()
    try:
        model = db.query(AIModel).filter(AIModel.is_default.is_(True)).first() or db.query(AIModel).first()
        if model is None:
            raise RuntimeError("尚未配置 AI 模型，无法生成投资框架摘要")
        service = db.query(AIService).filter(AIService.id == model.service_id).first()
        if service is None:
            raise RuntimeError("AI 模型缺少对应服务商配置")
        base_url, api_key, model_name = service.base_url, service.api_key, model.model
    finally:
        db.close()

    client = AIClient(base_url=base_url, api_key=api_key, model=model_name)
    return asyncio.run(client.chat(system, user, temperature=0.3))


def generate_framework(uid: str, cfg: Optional[dict] = None, chat_fn=None) -> Path:
    cfg = cfg or load_config()
    uids_cfg = cfg.get("uids", {})
    info = uids_cfg.get(uid, {})
    if not info.get("enabled", True):
        raise ValueError(f"{uid}({info.get('name', uid)}) 在配置中已禁用")

    name = info.get("name", uid)
    queries = cfg.get("framework_queries", DEFAULT_QUERIES)
    contexts = collect_contexts(uid, queries, cfg=cfg)
    if not contexts:
        raise ValueError(f"{uid}({name}) 无检索结果，无法生成框架摘要")

    task = SUMMARIZE_FRAMEWORK.format(uid=uid, name=name)
    answer = (chat_fn or _default_ai_chat)(SYSTEM_PROMPT, build_user_prompt(task, contexts))

    out_dir = framework_dir(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = name.replace("/", "_")
    out_path = out_dir / f"framework_{uid}_{safe_name}.md"
    out_path.write_text(answer, encoding="utf-8")
    print(f"[DONE] {uid}({name}) → {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="生成大V投资框架摘要")
    parser.add_argument("--uid", type=str, default=None, help="指定 UID，默认全部 enabled")
    args = parser.parse_args()

    cfg = load_config()
    if args.uid:
        generate_framework(args.uid, cfg=cfg)
        return

    for uid, info in cfg.get("uids", {}).items():
        if info.get("enabled", True):
            generate_framework(uid, cfg=cfg)


if __name__ == "__main__":
    main()
