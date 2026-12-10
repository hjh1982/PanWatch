"""公告服务：入库去重、查询/摘要、全文补全与 AI 解读编排。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

from sqlalchemy.orm import Session, defer

from src.modules.notifications import sources as notification_sources
from src.platform.notifications.notifier import NotifierManager
from src.platform.persistence.database import SessionLocal as MainSessionLocal
from src.platform.persistence.models import NotifyChannel, Position, Stock
from src.web.datetime import as_utc

from . import page as report_page
from .collector import AnnouncementItem, fetch_announcements, fetch_fulltext
from .models import AnnouncementRecord
from .storage import SessionLocal
from .rules import CATEGORY_TITLES, IMPORTANCE_LABELS, MAIL_CATEGORIES

logger = logging.getLogger(__name__)

BEIJING = timezone(timedelta(hours=8))
MAX_SCAN = 5000

LLM_SYSTEM_PROMPT = """你是A股公告分析助手。只根据公告标题和正文判断，不得编造事实。
请输出严格 JSON（不要 Markdown 代码块），字段：
{
  "tone": "利好|利空|中性",
  "importance": 0-3 的整数（3=重大，2=较重要，1=一般，0=例行）,
  "category": "一句话分类，如 增持/减持/业绩/重组/分红/回购/监管/定增/可转债/中性",
  "summary": "60字以内的公告要点",
  "impact": "40字以内对股价的可能影响，不确定就写中性"
}
正文缺失时只依据标题，并降低确定性。"""


# ── 时间边界 ──────────────────────────────────────────────────────────
def _beijing_day_start_utc(day: str) -> datetime:
    moment = datetime.strptime(str(day)[:10], "%Y-%m-%d").replace(tzinfo=BEIJING)
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _beijing_day_end_utc(day: str) -> datetime:
    moment = datetime.strptime(str(day)[:10], "%Y-%m-%d").replace(tzinfo=BEIJING)
    return (moment + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)


# ── 入库 ──────────────────────────────────────────────────────────────
def upsert_items(db: Session, items: Sequence[AnnouncementItem]) -> dict[str, int]:
    """按 art_code 幂等入库；已有 AI 结果在本次字段为空时保留。"""
    codes = [item.art_code for item in items]
    existing: dict[str, AnnouncementRecord] = {}
    for start in range(0, len(codes), 500):
        chunk = codes[start:start + 500]
        for record in db.query(AnnouncementRecord).filter(AnnouncementRecord.art_code.in_(chunk)).all():
            existing[record.art_code] = record

    inserted = updated = 0
    for item in items:
        record = existing.get(item.art_code)
        if record is None:
            db.add(
                AnnouncementRecord(
                    art_code=item.art_code,
                    symbols=list(item.symbols),
                    names=list(item.names),
                    title=item.title,
                    notice_date=item.notice_date,
                    column_type=item.column_type,
                    event_type=item.event_type,
                    importance=item.importance,
                    categories=list(item.categories),
                    suppressed=item.suppressed,
                    url=item.url,
                    pdf_url=item.pdf_url,
                )
            )
            inserted += 1
            continue
        record.symbols = list(item.symbols)
        record.names = list(item.names)
        record.title = item.title
        record.notice_date = item.notice_date
        record.column_type = item.column_type
        record.event_type = item.event_type
        record.importance = max(int(record.importance or 0), int(item.importance))
        record.categories = list(item.categories) or list(record.categories or [])
        record.suppressed = item.suppressed
        record.url = item.url
        record.pdf_url = item.pdf_url
        updated += 1
    db.commit()
    return {"fetched": len(items), "inserted": inserted, "updated": updated}


def refresh(
    db: Session,
    *,
    days: int = 2,
    start: date | str | None = None,
    end: date | str | None = None,
    symbols: Iterable[str] | None = None,
) -> dict[str, Any]:
    """抓取公告入库。

    默认窗口为「回溯 days 天 + 次日」：A 股盘后披露的公告常标为次日日期，
    抓取时一并收进来；显式指定 start/end 时不扩展。
    """
    today = date.today()
    if start or end:
        end_day = str(end or today)[:10]
        start_day = str(start or (datetime.strptime(end_day, "%Y-%m-%d").date() - timedelta(days=max(1, days) - 1)))[:10]
    else:
        end_day = str(today + timedelta(days=1))[:10]
        start_day = str(today - timedelta(days=max(1, days) - 1))[:10]
    items = fetch_announcements(start_day, end_day, stock_list=symbols)
    stats: dict[str, Any] = upsert_items(db, items)
    stats["start"] = start_day
    stats["end"] = end_day
    return stats


# ── 查询 ──────────────────────────────────────────────────────────────
def record_to_dict(record: AnnouncementRecord, *, include_fulltext: bool = False) -> dict[str, Any]:
    data = {
        "art_code": record.art_code,
        "symbols": list(record.symbols or []),
        "names": list(record.names or []),
        "title": record.title,
        "notice_date": as_utc(record.notice_date).isoformat(),
        "column_type": record.column_type or "",
        "event_type": record.event_type or "notice",
        "importance": int(record.importance or 0),
        "importance_label": IMPORTANCE_LABELS.get(int(record.importance or 0), "一般"),
        "categories": list(record.categories or []),
        "suppressed": bool(record.suppressed),
        "url": record.url or "",
        "pdf_url": record.pdf_url or "",
        "summary": record.summary or "",
        "impact": record.impact or "",
        "tone": record.tone or "",
        "llm_model": record.llm_model or "",
        "analyzed": record.analyzed_at is not None,
    }
    if include_fulltext:
        data["fulltext"] = record.fulltext or ""
    return data


def _symbol_text(record: AnnouncementRecord) -> str:
    pairs = []
    for index, symbol in enumerate(record.symbols or []):
        names = record.names or []
        name = names[index] if index < len(names) else ""
        pairs.append("%s(%s)" % (name, symbol) if name else str(symbol))
    return "、".join(pairs)


def query_records(
    db: Session,
    *,
    days: int | None = 3,
    start: date | str | None = None,
    end: date | str | None = None,
    symbols: Sequence[str] | None = None,
    categories: Sequence[str] | None = None,
    min_importance: int = 0,
    keyword: str = "",
    include_suppressed: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    query = db.query(AnnouncementRecord).options(defer(AnnouncementRecord.fulltext))
    if start:
        query = query.filter(AnnouncementRecord.notice_date >= _beijing_day_start_utc(start))
    if end:
        query = query.filter(AnnouncementRecord.notice_date < _beijing_day_end_utc(end))
    if not start and not end and days:
        query = query.filter(
            AnnouncementRecord.notice_date >= datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=int(days))
        )
    if min_importance:
        query = query.filter(AnnouncementRecord.importance >= int(min_importance))
    if not include_suppressed:
        query = query.filter(AnnouncementRecord.suppressed.is_(False))
    # 含例行公告时按时间/公告编号倒序；例行公告重要度为 0，按重要度排会永远落在分页窗口外
    if include_suppressed:
        order = (
            AnnouncementRecord.notice_date.desc(),
            AnnouncementRecord.art_code.desc(),
        )
    else:
        order = (AnnouncementRecord.importance.desc(), AnnouncementRecord.notice_date.desc())
    rows = query.order_by(*order).limit(MAX_SCAN).all()

    symbol_set = {str(symbol).strip() for symbol in symbols or [] if str(symbol).strip()}
    category_set = {str(category).strip() for category in categories or [] if str(category).strip()}
    text = (keyword or "").strip()

    filtered = []
    for record in rows:
        if symbol_set and not symbol_set.intersection(str(s) for s in record.symbols or []):
            continue
        if category_set and not category_set.intersection(str(c) for c in record.categories or []):
            continue
        if text:
            haystacks = [record.title or "", record.summary or ""]
            haystacks.extend(str(symbol) for symbol in record.symbols or [])
            haystacks.extend(str(name) for name in record.names or [])
            if not any(text in item for item in haystacks):
                continue
        filtered.append(record)

    total = len(filtered)
    page = filtered[max(0, offset):max(0, offset) + max(1, limit)]
    return {
        "items": [record_to_dict(record) for record in page],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def stats(db: Session, *, days: int = 3) -> dict[str, Any]:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=max(1, int(days)))
    rows = (
        db.query(AnnouncementRecord)
        .options(defer(AnnouncementRecord.fulltext))
        .filter(AnnouncementRecord.notice_date >= since)
        .all()
    )
    active = [record for record in rows if not record.suppressed]
    by_importance = {level: 0 for level in (0, 1, 2, 3)}
    for record in active:
        level = max(0, min(3, int(record.importance or 0)))
        by_importance[level] += 1
    return {
        "total": len(active),
        "routine": len(rows) - len(active),
        "important": by_importance[3],
        "analyzed": len([r for r in active if r.analyzed_at is not None]),
        "by_importance": by_importance,
    }


# ── 摘要 ──────────────────────────────────────────────────────────────
def portfolio_symbols() -> dict[str, list[str]]:
    db = MainSessionLocal()
    try:
        watch = [str(row.symbol) for row in db.query(Stock).all()]
        holdings = [
            str(row.symbol)
            for row in db.query(Stock.symbol).join(Position, Position.stock_id == Stock.id).distinct().all()
        ]
    finally:
        db.close()
    return {"holdings": holdings, "watch": watch}


def _digest_item(record: AnnouncementRecord) -> dict[str, Any]:
    data = record_to_dict(record)
    data["display"] = _symbol_text(record)
    data["time"] = as_utc(record.notice_date).astimezone(BEIJING).strftime("%m-%d %H:%M")
    return data


def build_digest(db: Session, *, days: int = 1, limit_per_section: int = 8) -> dict[str, Any]:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=max(1, int(days)))
    records = (
        db.query(AnnouncementRecord)
        .options(defer(AnnouncementRecord.fulltext))
        .filter(AnnouncementRecord.notice_date >= since)
        .order_by(AnnouncementRecord.importance.desc(), AnnouncementRecord.notice_date.desc())
        .limit(MAX_SCAN)
        .all()
    )
    symbols = portfolio_symbols()
    holdings = set(symbols["holdings"])
    watch = set(symbols["watch"])
    routine = len([record for record in records if record.suppressed])

    used: set[str] = set()
    sections: list[dict[str, Any]] = []

    def add_section(
        key: str,
        title: str,
        items: Iterable[AnnouncementRecord],
        limit: int | None = None,
        include_suppressed: bool = False,
    ) -> None:
        fresh = [
            record for record in items
            if (include_suppressed or not record.suppressed) and record.art_code not in used
        ]
        selected = fresh[: (limit or limit_per_section)]
        if not selected:
            return
        used.update(record.art_code for record in selected)
        sections.append({"key": key, "title": title, "items": [_digest_item(record) for record in selected]})

    add_section(
        "holdings",
        "持仓股公告",
        [r for r in records if holdings.intersection(r.symbols or [])],
        include_suppressed=True,
    )
    add_section("watchlist", "自选公告", [r for r in records if watch.intersection(r.symbols or [])])
    add_section("important", "重要公告", [r for r in records if int(r.importance or 0) >= 3])
    for category in MAIL_CATEGORIES:
        add_section(
            "category:%s" % category,
            CATEGORY_TITLES.get(category, category),
            [r for r in records if category in (r.categories or [])],
            limit=4,
        )

    shown = sum(len(section["items"]) for section in sections)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "days": days,
        "total": len([record for record in records if not record.suppressed]),
        "important": len([r for r in records if int(r.importance or 0) >= 3 and not r.suppressed]),
        "routine": routine,
        "shown": shown,
        "sections": sections,
    }


def render_text(digest: dict[str, Any]) -> str:
    lines = ["【公告摘要】%s" % digest.get("generated_at", "")[:10]]
    lines.append("共 %s 条 · 重要 %s · 例行 %s" % (digest.get("total", 0), digest.get("important", 0), digest.get("routine", 0)))
    for section in digest.get("sections") or []:
        lines.append("")
        lines.append("■ %s" % section["title"])
        for item in section["items"]:
            label = " [%s]" % item["importance_label"] if item.get("importance", 0) >= 2 else ""
            lines.append("· %s %s%s" % (item.get("display") or "", item.get("title", ""), label))
            if item.get("summary"):
                lines.append("  %s" % item["summary"])
    if not digest.get("sections"):
        lines.append("")
        lines.append("该时间段内没有需要关注的公告。")
    return "\n".join(lines).strip()


async def push_digest(db: Session, *, days: int = 1, base_url: str = "") -> dict[str, Any]:
    """生成公开报告页并推送链接；拿不到公开地址时回退为全文。"""
    digest = build_digest(db, days=days)
    text = render_text(digest)
    day = str(digest.get("generated_at", ""))[:10]
    summary = "共 %s 条 · 重要 %s · 例行 %s" % (
        digest.get("total", 0), digest.get("important", 0), digest.get("routine", 0),
    )
    main = MainSessionLocal()
    report_link = ""
    public_base = ""
    try:
        channels = (
            main.query(NotifyChannel)
            .filter(NotifyChannel.enabled.is_(True), NotifyChannel.is_default.is_(True))
            .all()
        )
        if not channels:
            channels = main.query(NotifyChannel).filter(NotifyChannel.enabled.is_(True)).all()
        if not channels:
            return {"channels": 0, "result": {"success": False, "error": "没有可用的通知渠道"}}
        report_link, public_base = report_page.create_digest_page(
            main, digest, request_base=base_url,
        )
        manager = NotifierManager()
        for channel in channels:
            manager.add_channel(channel.type, channel.config or {})
        notification_sources.announcement_digest(
            main,
            day=day,
            days=days,
            total=int(digest.get("total", 0)),
            important=int(digest.get("important", 0)),
            routine=int(digest.get("routine", 0)),
            url=report_link,
        )
        main.commit()
    finally:
        main.close()
    if public_base:
        content = "\n".join(["【公告摘要】%s" % day, summary, "报告页面：%s" % report_link])
    else:
        logger.warning("未配置 panwatch_base_url，公告摘要报告页无法在外部通知中打开，回退全文推送")
        content = text
    result = await manager.notify_with_result("公告摘要 %s 天" % days, content)
    return {
        "channels": len(channels),
        "result": result,
        "report_url": report_link if public_base else "",
    }


# ── AI 解读 ───────────────────────────────────────────────────────────
def parse_llm_json(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _apply_llm(record: AnnouncementRecord, data: dict[str, Any], model: str) -> None:
    tone = str(data.get("tone") or "").strip()
    record.tone = tone if tone in ("利好", "利空", "中性") else "中性"
    try:
        level = int(data.get("importance"))
        record.importance = max(int(record.importance or 0), max(0, min(3, level)))
    except (TypeError, ValueError):
        pass
    category = str(data.get("category") or "").strip()
    if category and category not in (record.categories or []):
        record.categories = list(record.categories or []) + [category]
    if data.get("summary"):
        record.summary = str(data["summary"]).strip()
    if data.get("impact"):
        record.impact = str(data["impact"]).strip()
    record.llm_model = model
    record.analyzed_at = datetime.now(timezone.utc).replace(tzinfo=None)


def fetch_missing_fulltext(art_code: str) -> str:
    """详情页按需补全文：独立会话，避免在线程间复用请求会话。"""
    db = SessionLocal()
    try:
        record = db.query(AnnouncementRecord).filter(AnnouncementRecord.art_code == art_code).first()
        if record is None:
            return ""
        if record.fulltext:
            return record.fulltext
        text = fetch_fulltext(art_code)
        if text:
            record.fulltext = text
            db.commit()
        return text
    finally:
        db.close()


async def analyze_record(db: Session, art_code: str, client) -> dict[str, Any] | None:
    record = db.query(AnnouncementRecord).filter(AnnouncementRecord.art_code == art_code).first()
    if record is None:
        return None
    if not record.fulltext:
        text = await asyncio.to_thread(fetch_fulltext, art_code)
        if text:
            record.fulltext = text
    body = (record.fulltext or "").strip()
    if len(body) > 3000:
        body = body[:3000] + "…"
    user_content = "\n".join(
        [
            "股票：%s" % (_symbol_text(record) or "未知"),
            "公告标题：%s" % record.title,
            "公告时间：%s" % as_utc(record.notice_date).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M"),
            "正文：%s" % (body or "（未获取，只能依据标题判断）"),
        ]
    )
    reply = await client.chat(LLM_SYSTEM_PROMPT, user_content, temperature=0.2)
    data = parse_llm_json(reply or "")
    if data is None:
        data = {"tone": "中性", "summary": (reply or "").strip()[:200]}
    model = getattr(client, "used_model_label", "") or getattr(client, "model", "")
    _apply_llm(record, data, model)
    db.commit()
    return record_to_dict(record)


async def analyze_recent(
    db: Session,
    client,
    *,
    days: int = 2,
    limit: int = 10,
    min_importance: int = 2,
    reanalyze: bool = False,
) -> dict[str, Any]:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=max(1, int(days)))
    query = (
        db.query(AnnouncementRecord)
        .filter(AnnouncementRecord.notice_date >= since)
        .filter(AnnouncementRecord.importance >= int(min_importance))
        .filter(AnnouncementRecord.suppressed.is_(False))
    )
    if not reanalyze:
        query = query.filter(AnnouncementRecord.analyzed_at.is_(None))
    records = query.order_by(AnnouncementRecord.importance.desc(), AnnouncementRecord.notice_date.desc()).limit(limit).all()

    ok = failed = 0
    for record in records:
        try:
            await analyze_record(db, record.art_code, client)
            ok += 1
        except Exception as exc:  # 单条失败不阻断其余公告
            db.rollback()
            failed += 1
            logger.warning("公告 AI 解读失败 art_code=%s: %s", record.art_code, exc)
    return {"candidates": len(records), "analyzed": ok, "failed": failed}
