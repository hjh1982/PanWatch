"""回购注销机会：从公告标题/全文提取比例、金额与进度，写入独立公告库。"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .collector import fetch_fulltext
from .models import AnnouncementRecord, BuybackCancelRecord
from .storage import SessionLocal

logger = logging.getLogger(__name__)

BEIJING = timezone(timedelta(hours=8))
MAX_SCAN = 800

_INCLUDE_RE = re.compile(r"回购注销|回购股份(?:用途)?[^，。；]{0,12}注销|注销[^，。；]{0,12}回购股份")
_EXCLUDE_RE = re.compile(
    r"募集资金|专户|法律意见|核查意见|监事会意见|薪酬与考核委员会|委员会关于|独立财务顾问|保荐|问询|关注函"
)
_A_SHARE_RE = re.compile(r"^(00\d{4}|30\d{4}|60\d{4}|68\d{4}|4\d{5}|8[3-9]\d{4}|92\d{4})$")

_RATIO_PATTERNS = (
    re.compile(r"占(?:公司)?(?:回购)?注销前[^。；]{0,60}?总股本(?:的)?(?:比例)?(?:为|约)?([0-9]+(?:\.[0-9]+)?)%"),
    re.compile(r"占(?:公司当前|公司目前|公司现)[^。；]{0,20}?总股本(?:的)?(?:比例)?(?:为|约)?([0-9]+(?:\.[0-9]+)?)%"),
    re.compile(r"占公司总股本(?:的)?(?:比例)?(?:为|约)?([0-9]+(?:\.[0-9]+)?)%"),
    re.compile(r"占(?:公司)?(?:当前|目前|现)?股本总额[^。；%]{0,15}?([0-9]+(?:\.[0-9]+)?)%"),
    re.compile(r"占总股本(?:的)?(?:比例)?(?:为|约)?([0-9]+(?:\.[0-9]+)?)%"),
    re.compile(r"占(?:公司)?存托凭证总数[^。；]{0,20}?比例为([0-9]+(?:\.[0-9]+)?)%"),
)
# 注销比例优先用「总股本由 X 减少至 Y」的差额，最贴近注销口径
_TOTAL_CHANGE_RE = re.compile(
    r"(?:总股本|股份总数|存托凭证总数)(?:将)?由([0-9,]+)(?:股|份)"
    r"(?:变更为|减少为|减少至|降至)([0-9,]+)(?:股|份)"
)
# 本次注销涉及金额（只算被注销部分）
_AMOUNT_PATTERNS = (
    re.compile(r"涉及回购注销金额(?:为|约)?([0-9,]+(?:\.\d+)?)元"),
    re.compile(r"(?:回购)?注销(?:股份)?金额(?:为|约)?([0-9,]+(?:\.\d+)?)元"),
)
# 计划回购金额：区间取上限；单值「为 X」视为本次回购总额（完成公告即实际执行完毕）
_PLAN_RANGE_RE = re.compile(
    r"(?:用于)?回购(?:股份)?(?:的)?资金总额(?:为)?(?:不低于|不少于)(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"
    r"(?:[（(]含(?:本数)?[)）])?[，、,；]?(?:且)?(?:不超过|不高于)(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"
)
_PLAN_CAP_RE = re.compile(
    r"(?:用于)?(?:本次)?[^。；]{0,12}?回购(?:股份)?(?:的)?资金总额(?:为)?(?:不超过|不高于)(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"
)
_PLAN_ACTUAL_RE = re.compile(
    r"(?:用于)?(?:本次)?[^。；]{0,12}?回购(?:股份)?(?:的)?资金总额为(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"
)
# 回购进度分子：整个回购计划的累计成交金额（区别于本次注销涉及的金额）
_PROGRAM_AMOUNT_PATTERNS = (
    re.compile(r"累计成交总金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"成交总金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"使用资金总额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"已支付(?:的)?总金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"(?<!已)支付(?:的)?总金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"(?:已回购|累计回购)(?:股份)?(?:的)?(?:累计)?金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"回购(?:股份)?(?:的)?(?:累计)?总金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"(?<!累计)成交金额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
    re.compile(r"支付(?:的)?资金总额(?:为|约)?(?:人民币)?([0-9,]+(?:\.\d+)?)(亿元|万元|元)"),
)
_CANCEL_SHARES_PATTERNS = (
    re.compile(r"本次[^。；]{0,15}?(?:回购)?注销[^。；]{0,15}?(?:数量为|共计|合计|为)([0-9,]+(?:\.\d+)?)(万股|股)"),
    re.compile(r"(?:共计|合计|共)(?:拟)?(?:回购)?注销[^。；]{0,15}?([0-9,]+(?:\.\d+)?)(万股|股)"),
    re.compile(r"注销(?:的)?(?:回购)?(?:股份|股票)?(?:共计|合计|数量为?)([0-9,]+(?:\.\d+)?)(万股|股)"),
)
_REPURCHASED_SHARES_PATTERNS = (
    re.compile(r"(?:累计|实际)回购(?:公司)?(?:股份)?(?:数量)?(?:为|约|共计|合计)?([0-9,]+(?:\.\d+)?)(万股|股)"),
    re.compile(r"回购(?:公司)?股份(?:数量)?(?:为|约|共计|合计)([0-9,]+(?:\.\d+)?)(万股|股)"),
)
_TOTAL_BEFORE_RE = re.compile(r"(?:总股本|股份总数)(?:将)?由([0-9,]+)股")
_TOTAL_NOW_RE = re.compile(r"(?:总股本|股份总数)(?:为)([0-9,]+)股")
_PURPOSE_PATTERNS = (
    re.compile(r"用途[^。；;]{0,40}?变更为[“\"']?([^。；;，,\"”']{2,40})"),
    re.compile(r"(?:回购股份|回购股票|本次回购|回购)?用途(?:变更)?(?:为|系|：|:)\s*([^。；;，,\"”']{2,40})"),
)
_PURPOSE_STRIP_RE = re.compile(r"^(?:用于|为|系|：|:)\s*")
_VALID_PROGRESS = {"completed", "implementing", "pending_agm", "board", "announced"}


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", "", text or "")


def _num(value: str) -> float:
    return float(value.replace(",", ""))


def is_buyback_cancel_title(title: str | None) -> bool:
    text = title or ""
    return bool(_INCLUDE_RE.search(text)) and not _EXCLUDE_RE.search(text)


def _unit_to_yuan(value: float, unit: str) -> float:
    if unit == "亿元":
        return value * 100_000_000
    if unit == "万元":
        return value * 10_000
    return value


def _ratio_from_total_change(flat: str) -> float | None:
    for match in _TOTAL_CHANGE_RE.finditer(flat):
        before = _num(match.group(1))
        after = _num(match.group(2))
        if before > after > 0:
            return round((before - after) / before * 100, 4)
    return None


def _shares_from(patterns: tuple[re.Pattern[str], ...], flat: str) -> float | None:
    for pattern in patterns:
        match = pattern.search(flat)
        if match:
            value = _num(match.group(1))
            unit = match.group(2) if match.lastindex and match.lastindex >= 2 else "股"
            return value * 10_000 if unit == "万股" else value
    return None


def _ratio_from_shares(flat: str) -> float | None:
    shares = _shares_from(_CANCEL_SHARES_PATTERNS, flat)
    if not shares:
        return None
    total = _TOTAL_BEFORE_RE.search(flat) or _TOTAL_NOW_RE.search(flat)
    if not total:
        return None
    base = _num(total.group(1))
    if base <= 0:
        return None
    return round(shares / base * 100, 4)


def parse_buyback_text(title: str | None, fulltext: str | None) -> dict[str, Any]:
    """从公告标题与正文解析注销比例、回购金额、回购进度与当前进度。"""
    flat = _norm(fulltext)
    head = _norm(title)

    ratio_pct = None
    for pattern in _RATIO_PATTERNS:
        match = pattern.search(flat)
        if match:
            ratio_pct = _num(match.group(1))
            break
    # 「拟注销数量不高于回购总量」只给上限，无确定注销比例
    variable = bool(re.search(r"(?:不高于|不超过)回购总量", flat))
    if variable:
        ratio_pct = None
    if ratio_pct is None and not variable:
        ratio_pct = _ratio_from_total_change(flat)
    if ratio_pct is None and not variable:
        ratio_pct = _ratio_from_shares(flat)

    amount_yuan = None
    for pattern in _AMOUNT_PATTERNS:
        match = pattern.search(flat)
        if match:
            amount_yuan = _num(match.group(1))
            break
    if amount_yuan is None and not variable:
        amount_yuan = _program_used(flat)
        if amount_yuan is not None:
            cancelled = _shares_from(_CANCEL_SHARES_PATTERNS, flat)
            repurchased = _shares_from(_REPURCHASED_SHARES_PATTERNS, flat)
            if cancelled and repurchased and cancelled < repurchased * 0.999:
                amount_yuan = None

    progress = _progress(head, flat)
    return {
        "ratio_pct": ratio_pct,
        "amount_yuan": amount_yuan,
        "purpose": parse_purpose(title, fulltext),
        "progress_pct": _progress_pct(flat, progress),
        "progress": progress,
    }


def parse_purpose(title: str | None, fulltext: str | None) -> str:
    """从公告标题/正文提取回购用途，无法命中明确表述时按公告类型归类。"""
    flat = _norm(fulltext)
    head = _norm(title)
    for pattern in _PURPOSE_PATTERNS:
        match = pattern.search(flat) or pattern.search(head)
        if not match:
            continue
        value = _PURPOSE_STRIP_RE.sub("", match.group(1)).strip("“”\"' ")
        if value:
            return value[:40]
    if "限制性股票" in head or ("限制性股票" in flat[:300] and "回购注销" in head):
        return "限制性股票回购注销"
    if "股权激励" in head or "员工持股计划" in head:
        return "股权激励或员工持股计划回购注销"
    if "减少注册资本" in head:
        return "注销并减少注册资本"
    if "注销" in head:
        return "回购股份注销"
    return ""


def _program_used(flat: str) -> float | None:
    for pattern in _PROGRAM_AMOUNT_PATTERNS:
        for match in pattern.finditer(flat):
            # 「累计出售回购股份...成交金额」是出售金额，不是回购金额
            if "出售" in flat[max(0, match.start() - 80):match.start()]:
                continue
            return _unit_to_yuan(_num(match.group(1)), match.group(2))
    return None


def _plan_total(flat: str) -> tuple[float | None, bool]:
    """返回（计划回购金额, 是否为本次实际总额）。区间计划取上限。"""
    match = _PLAN_RANGE_RE.search(flat)
    if match:
        return _unit_to_yuan(_num(match.group(3)), match.group(4)), False
    match = _PLAN_CAP_RE.search(flat)
    if match:
        return _unit_to_yuan(_num(match.group(1)), match.group(2)), False
    match = _PLAN_ACTUAL_RE.search(flat)
    if match:
        return _unit_to_yuan(_num(match.group(1)), match.group(2)), True
    return None, False


def _progress_pct(flat: str, progress: str) -> float | None:
    plan, is_actual = _plan_total(flat)
    if not plan or plan <= 0:
        return None
    used = _program_used(flat)
    if used is None and is_actual and progress == "completed":
        used = plan
    if used is None:
        return None
    return round(min(used / plan * 100, 100.0), 2)


def _progress(title: str, flat: str) -> str:
    if "完成" in title or "完毕" in title:
        return "completed"
    if "债权人" in title or "实施" in title:
        return "implementing"
    if re.search(r"尚需[^。；]{0,40}(?:股东会|股东大会)", flat) or "尚需提交" in flat:
        return "pending_agm"
    if "股东大会" in title and ("通过" in title or "审议" in title):
        return "implementing"
    if "董事会" in flat or "审议通过" in flat:
        return "board"
    return "announced"


def _pick_symbol(symbols: list[str], names: list[str]) -> tuple[str, str]:
    for index, symbol in enumerate(symbols or []):
        if _A_SHARE_RE.match(str(symbol)):
            name = names[index] if index < len(names or []) else ""
            return str(symbol), str(name or "")
    if symbols:
        name = names[0] if names else ""
        return str(symbols[0]), str(name or "")
    return "", ""


def sync_records(db: Session, *, days: int = 30, limit: int = 80) -> dict[str, Any]:
    """扫描近期公告，补全文并解析回购注销字段后入库。"""
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=max(1, int(days)))
    rows = (
        db.query(AnnouncementRecord)
        .filter(
            AnnouncementRecord.notice_date >= since,
            or_(
                AnnouncementRecord.title.like("%回购注销%"),
                AnnouncementRecord.title.like("%回购股份%注销%"),
                AnnouncementRecord.title.like("%注销%回购%"),
            ),
        )
        .order_by(AnnouncementRecord.notice_date.desc(), AnnouncementRecord.art_code.desc())
        .limit(MAX_SCAN)
        .all()
    )
    candidates = [row for row in rows if is_buyback_cancel_title(row.title)]
    candidate_codes = {row.art_code for row in candidates}

    # 标题不再符合条件的旧记录（如委员会意见、法律意见）一并清理
    stale = db.query(BuybackCancelRecord).filter(BuybackCancelRecord.notice_date >= since)
    if candidate_codes:
        stale = stale.filter(~BuybackCancelRecord.art_code.in_(candidate_codes))
    removed = stale.delete(synchronize_session=False)
    db.commit()

    fetched = failed = saved = 0
    completed_symbols: set[str] = set()
    for record in candidates:
        event = db.get(BuybackCancelRecord, record.art_code)
        if event is not None and (event.deleted or event.manual_edited):
            continue
        text = record.fulltext or ""
        if not text and fetched + failed < limit:
            try:
                text = fetch_fulltext(record.art_code) or ""
                if text:
                    record.fulltext = text
                    db.commit()
                fetched += 1
            except Exception as exc:
                failed += 1
                logger.warning("回购注销公告全文抓取失败 art_code=%s: %s", record.art_code, exc)

        symbol, name = _pick_symbol(record.symbols or [], record.names or [])
        if not symbol or symbol in completed_symbols:
            continue
        parsed = parse_buyback_text(record.title, text)
        if parsed["progress"] == "completed":
            # 已完成注销的不统计，删除该公司本公告及之前的所有记录
            completed_symbols.add(symbol)
            removed += (
                db.query(BuybackCancelRecord)
                .filter(
                    BuybackCancelRecord.symbol == symbol,
                    BuybackCancelRecord.notice_date <= record.notice_date,
                )
                .delete(synchronize_session=False)
            )
            continue
        if event is None:
            event = BuybackCancelRecord(art_code=record.art_code)
            db.add(event)
        event.symbol = symbol
        event.name = name
        event.title = record.title or ""
        event.notice_date = record.notice_date
        event.ratio_pct = parsed["ratio_pct"]
        event.amount_yuan = parsed["amount_yuan"]
        event.purpose = parsed["purpose"]
        event.progress_pct = parsed["progress_pct"]
        event.progress = parsed["progress"]
        event.url = record.url or ""
        saved += 1

    db.commit()
    return {
        "candidates": len(candidates),
        "fulltext_fetched": fetched,
        "failed": failed,
        "saved": saved,
        "removed": removed,
    }


def sync_recent(*, days: int = 30, limit: int = 80) -> dict[str, Any]:
    """独立会话执行同步，便于在线程中调用。"""
    db = SessionLocal()
    try:
        return sync_records(db, days=days, limit=limit)
    finally:
        db.close()


def _date_text(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d")


_STAGE_RANK = {"completed": 4, "implementing": 3, "pending_agm": 2, "board": 1, "announced": 0}


def event_payload(row: BuybackCancelRecord) -> dict[str, Any]:
    return {
        "art_code": row.art_code,
        "code": row.symbol,
        "name": row.name,
        "purpose": row.purpose or "",
        "title": row.title,
        "notice_date": _date_text(row.notice_date),
        "ratio_pct": row.ratio_pct,
        "amount_yuan": row.amount_yuan,
        "progress_pct": row.progress_pct,
        "progress": row.progress,
        "url": row.url,
        "manual_edited": bool(row.manual_edited),
    }


def update_event(db: Session, art_code: str, **updates: Any) -> BuybackCancelRecord:
    """手动编辑回购注销记录，编辑后同步不再覆盖解析字段。"""
    event = db.get(BuybackCancelRecord, art_code)
    if event is None or event.deleted:
        raise LookupError("未找到该回购注销记录")
    allowed = {
        "symbol", "name", "purpose", "title", "notice_date",
        "ratio_pct", "amount_yuan", "progress_pct", "progress", "url",
    }
    for field, value in updates.items():
        if field not in allowed:
            raise ValueError(f"不支持的字段：{field}")
        if field in ("ratio_pct", "progress_pct", "amount_yuan"):
            if value is None:
                setattr(event, field, None)
                continue
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{field} 必须是数字") from exc
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"{field} 不能为负数")
            if field != "amount_yuan" and number > 100:
                raise ValueError(f"{field} 不能超过 100")
            setattr(event, field, round(number, 4))
        elif field == "progress":
            if value not in _VALID_PROGRESS:
                raise ValueError("未知的回购进度")
            event.progress = value
        elif field == "notice_date":
            try:
                day = datetime.strptime(str(value).strip()[:10], "%Y-%m-%d")
            except (TypeError, ValueError) as exc:
                raise ValueError("公告日期格式应为 YYYY-MM-DD") from exc
            event.notice_date = day - timedelta(hours=8)
        else:
            text = str(value or "").strip()
            if field == "symbol":
                if not text or len(text) > 16:
                    raise ValueError("股票代码不能为空且不超过 16 位")
            elif field == "name" and len(text) > 64:
                raise ValueError("公司名称不超过 64 字")
            elif field == "purpose" and len(text) > 128:
                raise ValueError("回购用途不超过 128 字")
            setattr(event, field, text)
    event.manual_edited = True
    db.commit()
    db.refresh(event)
    return event


def delete_event(db: Session, art_code: str) -> None:
    """删除整条回购注销记录（保留软删除标记，刷新公告时不复活）。"""
    event = db.get(BuybackCancelRecord, art_code)
    if event is None or event.deleted:
        raise LookupError("未找到该回购注销记录")
    event.deleted = True
    db.commit()


def list_events(db: Session, *, days: int = 30, limit: int = 50) -> dict[str, Any]:
    """按公司取最新一条公告（同日取阶段更靠后的），已完成注销的不统计。"""
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=max(1, int(days)))
    rows = (
        db.query(BuybackCancelRecord)
        .filter(
            BuybackCancelRecord.notice_date >= since,
            BuybackCancelRecord.progress != "completed",
            BuybackCancelRecord.deleted.is_(False),
        )
        .order_by(BuybackCancelRecord.notice_date.desc(), BuybackCancelRecord.art_code.desc())
        .limit(MAX_SCAN)
        .all()
    )
    rows.sort(key=lambda row: (row.notice_date, _STAGE_RANK.get(row.progress, 0), row.art_code), reverse=True)
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    summary = {"implementing": 0, "pending_agm": 0, "board": 0, "announced": 0}
    for row in rows:
        if row.symbol in seen:
            continue
        seen.add(row.symbol)
        summary[row.progress] = summary.get(row.progress, 0) + 1
        items.append(event_payload(row))
        if len(items) >= limit:
            break
    return {
        "as_of": datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M"),
        "days": days,
        "count": len(items),
        "summary": summary,
        "items": items,
    }