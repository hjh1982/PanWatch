"""每日主线日历：东财概念板块（原名）打分判定当日主线，并支持近数月回填。

口径：
- 板块池：东方财富概念板块，剔除指数/统计/资金风格类非题材板块
- 横截面打分：当日涨幅 50% + 3 日涨幅 25% + 成交额较前 5 日均值放大 15% + 换手率 10%
- 入选门槛：当日涨幅 >= 2.5%、3 日涨幅 > 0、成交额放大 >= 1.15、涨幅分位 >= 95、综合分 >= 75
- 每天最多 2 条主线，同日综合分前 5 存为候选供"回看"
"""

from __future__ import annotations

import asyncio
import html as html_lib
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session

from src.platform.marketdata.collectors.market_http import fetch_source, market_get
from src.platform.persistence.database import SessionLocal
from src.platform.persistence.models import MarketMainlineDay
from src.platform.runtime.config import Settings
from src.platform.scheduling.trading_calendar import calendar_known, is_trading_day

logger = logging.getLogger(__name__)

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_HEADERS = {"User-Agent": _UA, "Referer": "https://quote.eastmoney.com/"}
_UT = "8dec03ba335b81bf4ebdf7b29ec27d15"

_BOARD_LIST_URL = "http://80.push2delay.eastmoney.com/api/qt/clist/get"
_BOARD_LIST_FALLBACK_URL = "https://data.eastmoney.com/bkzj/gn.html"
_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

# 横截面打分权重与门槛（可按真实数据校准）
WEIGHT_RET1 = 0.50
WEIGHT_RET3 = 0.25
WEIGHT_AMOUNT_RATIO = 0.15
WEIGHT_TURNOVER = 0.10
MIN_RET1 = 2.5
MIN_RET3 = 0.0
MIN_AMOUNT_RATIO = 1.15
MIN_RANK1 = 95.0
MIN_SCORE = 75.0
MAX_DAILY_MAINLINES = 2
MAX_CANDIDATES = 5

# 东财概念板块页混入的统计/风格/资金类板块，不能当题材主线
_NOISE_KEYWORDS = (
    "昨日",
    "最近多板",
    "百日新高",
    "近期新高",
    "历史新高",
    "近期新低",
    "历史新低",
    "融资融券",
    "深股通",
    "沪股通",
    "陆股通",
    "微盘股",
    "小盘股",
    "中盘股",
    "大盘股",
    "中证500",
    "沪深300",
    "上证50",
    "上证180",
    "上证380",
    "中证1000",
    "创业板综",
    "MSCI",
    "富时罗素",
    "标普道琼斯",
    "标准普尔",
    "机构重仓",
    "基金重仓",
    "QFII重仓",
    "社保重仓",
    "养老金",
    "预盈预增",
    "预亏预减",
    "破净股",
    "低价股",
    "百元股",
    "ST股",
    "次新股",
    "注册制次新股",
    "AH股",
    "B股",
    "GDR",
    "转债标的",
    "增发预案",
    "增发募集",
    "龙虎榜",
    "资金前十",
    "成交前十",
    "换手前十",
    "振幅前十",
    "涨幅前十",
    "跌幅前十",
    "股权激励",
)
_YEAR_REPORT_PATTERN = re.compile(
    r"^(?:19|20)\d{2}.*(?:预增|预减|预盈|预亏|扭亏|首亏|续亏|略增|略减|中报|年报|一季报|三季报)"
)

# 抓取节奏：串行匀速 + 间歇暂停，避免连续请求触发东财 WAF
_KLINE_MIN_INTERVAL_S = 0.5
_PAUSE_EVERY = 35
_PAUSE_SECONDS = 6.0
_CONSECUTIVE_ERRORS_LIMIT = 12
_MIN_BOARDS_RATIO = 0.7
_KLINE_LOOKBACK_DAYS = 35
_MARKET_CLOSE_READY_HOUR = 15
_MARKET_CLOSE_READY_MINUTE = 5


def _local_now() -> datetime:
    tz_name = Settings().app_timezone or "Asia/Shanghai"
    return datetime.now(ZoneInfo(tz_name))


def _to_float(value) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in ("-", "--", "null", "None"):
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _is_noise_board(name: str) -> bool:
    if not name:
        return True
    if any(keyword in name for keyword in _NOISE_KEYWORDS):
        return True
    return bool(_YEAR_REPORT_PATTERN.match(name))


def is_noise_board(name: str) -> bool:
    """概念板块是否属于统计/风格/资金类非题材噪声（异动板块云图复用同一口径）。"""
    return _is_noise_board(name)


def _clean_boards(rows: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for row in rows:
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or "").strip()
        if not re.fullmatch(r"BK\d{4}", code) or not name:
            continue
        if code in seen or _is_noise_board(name):
            continue
        seen.add(code)
        out.append({"code": code, "name": name})
    out.sort(key=lambda item: item["code"])
    return out


def parse_clist_payload(payload) -> list[dict]:
    """解析东财 clist 概念板块列表。"""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    diff = data.get("diff")
    if isinstance(diff, dict):
        diff = list(diff.values())
    if not isinstance(diff, list):
        return []
    rows: list[dict] = []
    for item in diff:
        if not isinstance(item, dict):
            continue
        code = str(item.get("f12") or "").strip()
        name = str(item.get("f14") or "").strip()
        if code and name:
            rows.append({"code": code, "name": name})
    return _clean_boards(rows)


def parse_gn_html(raw) -> list[dict]:
    """解析 data.eastmoney.com/bkzj/gn.html 的概念板块弹层，作为 clist 不可用时的兜底。"""
    if not isinstance(raw, str) or not raw:
        return []
    blocks = raw.split("pop-cont")
    best: list[dict] = []
    for block in blocks[1:]:
        found = re.findall(r'href="/bkzj/(BK\d+)\.html"[^>]*>([^<]+)</a>', block)
        rows = [
            {"code": code, "name": html_lib.unescape(name).strip()}
            for code, name in found
            if name.strip()
        ]
        if len(rows) > len(best):
            best = rows
    return _clean_boards(best)


def parse_kline_payload(payload) -> list[dict]:
    """解析东财板块日线：f51 日期, f52 开, f53 收, f54 高, f55 低, f56 量, f57 额,
    f58 振幅, f59 涨跌幅, f60 涨跌额, f61 换手率。"""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    klines = data.get("klines")
    if not isinstance(klines, list):
        return []
    bars: list[dict] = []
    for raw in klines:
        if not isinstance(raw, str):
            continue
        parts = raw.split(",")
        if len(parts) < 11:
            continue
        day = parts[0].strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue
        open_ = _to_float(parts[1])
        close = _to_float(parts[2])
        high = _to_float(parts[3])
        low = _to_float(parts[4])
        volume = _to_float(parts[5])
        amount = _to_float(parts[6])
        if None in (open_, close, high, low, volume, amount) or close <= 0:
            continue
        bars.append(
            {
                "date": day,
                "open": open_,
                "close": close,
                "high": high,
                "low": low,
                "volume": volume,
                "amount": amount,
                "amplitude": _to_float(parts[7]),
                "change_pct": _to_float(parts[8]),
                "change_amount": _to_float(parts[9]),
                "turnover": _to_float(parts[10]),
            }
        )
    bars.sort(key=lambda bar: bar["date"])
    return bars


def fetch_concept_boards() -> list[dict]:
    """获取东财概念板块列表；clist 失败时回退到 gn.html 静态页解析。"""
    with fetch_source("market_mainline"):
        payload = market_get(
            _BOARD_LIST_URL,
            host_key="push2delay.eastmoney.com",
            params={
                "pn": "1",
                "pz": "1000",
                "po": "1",
                "np": "1",
                "fltt": "2",
                "invt": "2",
                "fid": "f3",
                "fs": "m:90+t:3+f:!50",
                "fields": "f12,f14",
                "ut": _UT,
            },
            headers=_HEADERS,
            min_interval_s=0.3,
            retries=1,
            timeout=8,
            parse="json",
            force_ipv4=True,
            log_label="东财概念板块列表",
        )
        boards = parse_clist_payload(payload)
        if boards:
            return boards
        raw = market_get(
            _BOARD_LIST_FALLBACK_URL,
            host_key="data.eastmoney.com",
            headers=_HEADERS,
            retries=1,
            timeout=12,
            parse="text",
            log_label="东财概念板块页",
        )
        return parse_gn_html(raw)


def fetch_board_klines(code: str, beg: str, end: str) -> list[dict]:
    with fetch_source("market_mainline"):
        payload = market_get(
            _KLINE_URL,
            host_key="push2his.eastmoney.com",
            params={
                "secid": f"90.{code}",
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                "klt": "101",
                "fqt": "1",
                "beg": beg,
                "end": end,
                "ut": _UT,
                "_": str(int(time.time() * 1000)),
            },
            headers=_HEADERS,
            min_interval_s=_KLINE_MIN_INTERVAL_S,
            retries=1,
            timeout=8,
            total_timeout=20,
            backoff=0.8,
            jitter=0.4,
            parse="json",
            force_ipv4=True,
            symbol=code,
            log_label=f"东财板块日线 {code}",
        )
    return parse_kline_payload(payload)


def percentile_ranks(values: list[float]) -> list[float]:
    """升序百分位（0~100，均值处理并列），最高值为 100。"""
    n = len(values)
    if n == 0:
        return []
    if n == 1:
        return [100.0]
    order = sorted(range(n), key=lambda idx: values[idx])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_rank = (i + 1 + j + 1) / 2.0
        pct = (avg_rank - 1.0) / (n - 1) * 100.0
        for k in range(i, j + 1):
            ranks[order[k]] = pct
        i = j + 1
    return ranks


def _metrics_at(bars: list[dict], idx: int) -> dict | None:
    if idx < 5:
        return None
    bar = bars[idx]
    close = bar["close"]
    c3 = bars[idx - 3]["close"]
    c5 = bars[idx - 5]["close"]
    if c3 <= 0 or c5 <= 0 or close <= 0:
        return None
    prev_amounts = [b["amount"] for b in bars[idx - 5 : idx] if b.get("amount") and b["amount"] > 0]
    if len(prev_amounts) < 5:
        return None
    avg_amount = sum(prev_amounts) / len(prev_amounts)
    amount = bar.get("amount") or 0.0
    if amount <= 0 or avg_amount <= 0:
        return None
    ret1 = bar.get("change_pct")
    if ret1 is None:
        prev_close = bars[idx - 1]["close"]
        if prev_close <= 0:
            return None
        ret1 = (close / prev_close - 1.0) * 100.0
    turnover = bar.get("turnover")
    if turnover is None:
        turnover = 0.0
    return {
        "close": close,
        "amount": amount,
        "ret1": ret1,
        "ret3": (close / c3 - 1.0) * 100.0,
        "ret5": (close / c5 - 1.0) * 100.0,
        "amount_ratio": amount / avg_amount,
        "turnover": turnover,
    }


def _format_item(raw: dict, rank: int | None = None) -> dict:
    item = {
        "code": raw["code"],
        "name": raw["name"],
        "score": round(raw["score"], 2),
        "ret1": round(raw["ret1"], 2),
        "ret3": round(raw["ret3"], 2),
        "ret5": round(raw["ret5"], 2),
        "amount_ratio": round(raw["amount_ratio"], 2),
        "turnover": round(raw["turnover"], 2),
        "rank_pct": round(raw["rank_pct"], 1),
        "close": round(raw["close"], 2),
        "amount": round(raw["amount"], 2),
    }
    if rank is not None:
        item["rank"] = rank
    return item


def compute_days(series_by_board: dict[str, dict], trade_dates: list[str]) -> dict[str, dict]:
    """对每个交易日做横截面打分并选出主线。series_by_board: code -> {code,name,bars}。"""
    index_by_board: dict[str, dict[str, int]] = {}
    for code, board in series_by_board.items():
        bars = board.get("bars") or []
        index_by_board[code] = {bar["date"]: idx for idx, bar in enumerate(bars)}

    results: dict[str, dict] = {}
    for trade_date in sorted(trade_dates):
        rows: list[dict] = []
        for code, board in series_by_board.items():
            idx = index_by_board[code].get(trade_date)
            if idx is None:
                continue
            metrics = _metrics_at(board.get("bars") or [], idx)
            if metrics is None:
                continue
            rows.append(
                {
                    "code": code,
                    "name": board.get("name") or code,
                    **metrics,
                }
            )
        if not rows:
            results[trade_date] = {
                "has_mainline": False,
                "items": [],
                "candidates": [],
                "board_count": 0,
            }
            continue

        rank1 = percentile_ranks([row["ret1"] for row in rows])
        rank3 = percentile_ranks([row["ret3"] for row in rows])
        rank_amt = percentile_ranks([row["amount_ratio"] for row in rows])
        rank_turn = percentile_ranks([row["turnover"] for row in rows])

        scored: list[dict] = []
        for row, p1, p3, pa, pt in zip(rows, rank1, rank3, rank_amt, rank_turn):
            score = (
                WEIGHT_RET1 * p1
                + WEIGHT_RET3 * p3
                + WEIGHT_AMOUNT_RATIO * pa
                + WEIGHT_TURNOVER * pt
            )
            scored.append({**row, "rank_pct": p1, "score": score})
        scored.sort(key=lambda item: (-item["score"], -item["ret1"], item["code"]))

        qualified = [
            item
            for item in scored
            if item["ret1"] >= MIN_RET1
            and item["ret3"] > MIN_RET3
            and item["amount_ratio"] >= MIN_AMOUNT_RATIO
            and item["rank_pct"] >= MIN_RANK1
            and item["score"] >= MIN_SCORE
        ]
        items = [
            _format_item(item, rank=rank)
            for rank, item in enumerate(qualified[:MAX_DAILY_MAINLINES], start=1)
        ]
        candidates = [_format_item(item) for item in scored[:MAX_CANDIDATES]]
        results[trade_date] = {
            "has_mainline": bool(items),
            "items": items,
            "candidates": candidates,
            "board_count": len(scored),
        }
    return results


def latest_scorable_date(now: datetime | None = None) -> date:
    """最新可评分交易日：收盘（15:05）前取上一交易日。"""
    now = now or _local_now()
    tz_name = Settings().app_timezone or "Asia/Shanghai"
    zone = ZoneInfo(tz_name)
    if now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    else:
        now = now.astimezone(zone)
    current = now.date()
    cutoff = now.replace(
        hour=_MARKET_CLOSE_READY_HOUR,
        minute=_MARKET_CLOSE_READY_MINUTE,
        second=0,
        microsecond=0,
    )
    day = current - timedelta(days=1) if now < cutoff else current
    for _ in range(31):
        if is_trading_day("CN", day) or (not calendar_known("CN", day) and day.weekday() < 5):
            return day
        day -= timedelta(days=1)
    return current


def trading_days_between(start: date, end: date) -> list[str]:
    out: list[str] = []
    day = start
    while day <= end:
        if is_trading_day("CN", day) or (not calendar_known("CN", day) and day.weekday() < 5):
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def refresh_start(day: date) -> date:
    """取数起点：往前多取一段，保证 3 日涨幅与 5 日均额可算。"""
    return day - timedelta(days=_KLINE_LOOKBACK_DAYS)


def save_days(db: Session, results: dict[str, dict]) -> int:
    if not results:
        return 0
    dates = list(results.keys())
    existing = {
        row.trade_date: row
        for row in db.query(MarketMainlineDay).filter(MarketMainlineDay.trade_date.in_(dates)).all()
    }
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for trade_date, result in sorted(results.items()):
        row = existing.get(trade_date)
        if row is None:
            row = MarketMainlineDay(trade_date=trade_date)
            db.add(row)
        row.has_mainline = bool(result.get("has_mainline"))
        row.board_count = int(result.get("board_count") or 0)
        row.items = result.get("items") or []
        row.candidates = result.get("candidates") or []
        row.generated_at = now
    db.commit()
    return len(results)


def _parse_month(month: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{4})-(\d{2})", str(month or "").strip())
    if not match:
        raise ValueError("月份格式应为 YYYY-MM")
    year, mon = int(match.group(1)), int(match.group(2))
    if mon < 1 or mon > 12 or year < 2000 or year > 2100:
        raise ValueError("月份超出支持范围")
    return year, mon


def _month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def month_payload(db: Session, month: str, now: datetime | None = None) -> dict:
    """返回指定月份每日主线（含未覆盖/无主线/待更新状态）。"""
    year, mon = _parse_month(month)
    month_start = date(year, mon, 1)
    month_end = _month_end(year, mon)
    local_now = now or _local_now()
    tz_name = Settings().app_timezone or "Asia/Shanghai"
    zone = ZoneInfo(tz_name)
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=zone)
    today = local_now.astimezone(zone).date()

    if month_start > today:
        trade_dates: list[str] = []
    else:
        if year == today.year and mon == today.month:
            visible_end = latest_scorable_date(local_now)
        else:
            visible_end = month_end
        trade_dates = trading_days_between(month_start, min(month_end, visible_end))

    rows = {
        row.trade_date: row
        for row in db.query(MarketMainlineDay)
        .filter(MarketMainlineDay.trade_date.in_(trade_dates))
        .all()
    } if trade_dates else {}

    days: list[dict] = []
    covered_days = 0
    mainline_days = 0
    for day_text in trade_dates:
        day_date = date.fromisoformat(day_text)
        row = rows.get(day_text)
        covered = row is not None
        has_mainline = bool(row.has_mainline) if row else False
        if covered:
            covered_days += 1
        if has_mainline:
            mainline_days += 1
        days.append(
            {
                "date": day_text,
                "weekday": day_date.isoweekday(),
                "covered": covered,
                "has_mainline": has_mainline,
                "items": (row.items or []) if row else [],
                "candidates": (row.candidates or []) if row else [],
            }
        )

    return {
        "month": f"{year:04d}-{mon:02d}",
        "trading_days": len(days),
        "covered_days": covered_days,
        "mainline_days": mainline_days,
        "days": days,
    }


class MainlineUnavailable(RuntimeError):
    """东财数据源不可用，本次主线未更新。"""


def _resolve_session(db: Session | None = None) -> tuple[Session | None, Session]:
    """返回 (自建会话, 使用会话)；自建会话由调用方关闭。"""
    if db is not None:
        return None, db
    session = SessionLocal()
    return session, session


def _load_boards_series(beg: date, end: date) -> dict[str, dict]:
    """拉取板块列表与区间日线，返回可用板块序列；数据源不可用抛 MainlineUnavailable。"""
    boards = fetch_concept_boards()
    if not boards:
        raise MainlineUnavailable("无法获取东财概念板块列表")

    beg_text = beg.strftime("%Y%m%d")
    end_text = end.strftime("%Y%m%d")
    series: dict[str, dict] = {}
    ok = 0
    consecutive = 0
    for index, board in enumerate(boards, start=1):
        if index > 1 and (index - 1) % _PAUSE_EVERY == 0:
            time.sleep(_PAUSE_SECONDS)
        bars = fetch_board_klines(board["code"], beg_text, end_text)
        if bars:
            ok += 1
            consecutive = 0
            series[board["code"]] = {
                "code": board["code"],
                "name": board["name"],
                "bars": bars,
            }
            continue
        consecutive += 1
        if consecutive >= _CONSECUTIVE_ERRORS_LIMIT:
            raise MainlineUnavailable("东财板块日线接口连续失败，主线未更新")

    if ok == 0 or ok < len(boards) * _MIN_BOARDS_RATIO:
        raise MainlineUnavailable(f"东财板块日线仅成功 {ok}/{len(boards)} 个，主线未更新")
    return series


def refresh_day(
    day: date | None = None,
    now: datetime | None = None,
    db: Session | None = None,
) -> dict:
    """计算并写入指定交易日的主线；day 为空时取最新可评分交易日。"""
    day = day or latest_scorable_date(now)
    trade_date = day.isoformat()
    series = _load_boards_series(refresh_start(day), day)
    result = compute_days(series, [trade_date]).get(trade_date) or {}
    if not result.get("board_count"):
        raise MainlineUnavailable("当日没有可用的板块日线，主线未更新")

    own_db, session = _resolve_session(db)
    try:
        save_days(session, {trade_date: result})
    finally:
        if own_db is not None:
            own_db.close()
    logger.info(
        "[主线日历] %s 已更新：板块 %s 个，主线 %s 条",
        trade_date,
        result.get("board_count"),
        len(result.get("items") or []),
    )
    return {"trade_date": trade_date, **result}


def refresh_dates(dates: list[date], db: Session | None = None) -> dict:
    """按日期列表回填主线（共用一轮板块/日线取数）；日线中缺失的日期不写库。"""
    unique = sorted({d for d in dates if isinstance(d, date)})
    if not unique:
        return {"days": [], "board_count": 0, "updated": 0}

    beg = min(refresh_start(d) for d in unique)
    end = max(unique)
    series = _load_boards_series(beg, end)
    target = [d.isoformat() for d in unique]
    results = {k: v for k, v in compute_days(series, target).items() if v.get("board_count")}

    own_db, session = _resolve_session(db)
    try:
        updated = save_days(session, results)
    finally:
        if own_db is not None:
            own_db.close()
    board_count = next(iter(results.values())).get("board_count", 0) if results else 0
    logger.info("[主线日历] 回填 %s 天：板块 %s 个", len(results), board_count)
    return {"days": sorted(results.keys()), "board_count": board_count, "updated": updated}


def refresh_month(month: str, now: datetime | None = None, db: Session | None = None) -> dict:
    """回填指定月份的交易日主线；当前月只算到最新可评分日。"""
    year, mon = _parse_month(month)
    month_start = date(year, mon, 1)
    month_end = _month_end(year, mon)
    local_now = now or _local_now()
    today = latest_scorable_date(local_now)
    if month_start > today:
        return {"month": f"{year:04d}-{mon:02d}", "days": [], "board_count": 0, "updated": 0}
    end = min(month_end, today)

    dates = [date.fromisoformat(d) for d in trading_days_between(month_start, end)]
    out = refresh_dates(dates, db=db)
    out["month"] = f"{year:04d}-{mon:02d}"
    return out


def refresh_latest_day(now: datetime | None = None) -> dict:
    """兼容旧入口：计算并写入最新可评分交易日。"""
    return refresh_day(None, now=now)


class MainlineScheduler:
    """每个交易日收盘后计算当天主线（数据源不可用时只记日志，不写库）。"""

    def __init__(
        self,
        timezone: str = "Asia/Shanghai",
        hour: int = 15,
        minute: int = 25,
    ):
        self.scheduler = AsyncIOScheduler(timezone=timezone)
        self.hour = max(0, min(23, int(hour)))
        self.minute = max(0, min(59, int(minute)))
        self._running = False

    async def _job(self):
        if self._running:
            logger.debug("[主线日历] 上一轮仍在执行，跳过本轮")
            return
        self._running = True
        try:
            await asyncio.to_thread(refresh_latest_day)
        except MainlineUnavailable as exc:
            logger.warning("[主线日历] 今日主线未更新: %s", exc)
        except Exception as exc:
            logger.exception("[主线日历] 收盘更新异常: %s", exc)
        finally:
            self._running = False

    def start(self) -> None:
        self.scheduler.add_job(
            self._job,
            "cron",
            day_of_week="mon-fri",
            hour=self.hour,
            minute=self.minute,
            jitter=120,
            id="market_mainline_daily",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.start()
        from src.platform.scheduling.scheduler_registry import register

        register("market_mainlines", self.scheduler)
        logger.info("主线日历调度器已启动（交易日 %02d:%02d）", self.hour, self.minute)

    def shutdown(self) -> None:
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass
