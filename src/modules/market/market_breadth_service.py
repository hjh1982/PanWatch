"""东财涨跌统计：全市场 A 股涨跌家数与涨跌幅分布。

口径：
- 数据源：东方财富 push2ex ``getTopicZDFenBu``（行情中心「涨跌分布」）
- 分档：-11 = 跌停、-10..-1 = 跌幅整数档、0 = 平盘、1..10 = 涨幅整数档、11 = 涨停；
  各档家数之和即全市场 A 股家数（沪深京）
- 上涨/下跌/平盘：涨跌幅 >0 / <0 / =0 的家数合计
- 涨停/跌停：取 ±11 档，与东财涨停池/跌停池的 ``tc`` 一致
- 分时曲线：东财不提供涨跌家数历史，由本服务在盘中每分钟采样落库
  （``market_breadth_samples``），接口随快照返回该交易日的采样序列
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from src.platform.marketdata.collectors.market_http import TTLCache, fetch_source, market_get

logger = logging.getLogger(__name__)

_URL = "https://push2ex.eastmoney.com/getTopicZDFenBu"
_HOST_KEY = "push2ex.eastmoney.com"
_UT = "7eea3edcaed734bea9cbfc24409ed989"
_DPT = "wz.ztzt"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://quote.eastmoney.com/",
}

# 分档极值：±11 为涨跌停专用档
MIN_PCT = -11
MAX_PCT = 11
LIMIT_UP_PCT = 11
LIMIT_DOWN_PCT = -11

_TTL = 60.0
_CACHE = TTLCache(default_ttl_sec=_TTL, max_size=8)
_LOCK = threading.Lock()

# A 股连续竞价时段（北京时间，按当日 0 点起的分钟数）：09:30–11:30、13:00–15:00
_CN_TZ = ZoneInfo("Asia/Shanghai")
_MORNING_MINUTES = (9 * 60 + 30, 11 * 60 + 30)
_AFTERNOON_MINUTES = (13 * 60, 15 * 60)


class MarketBreadthUnavailable(RuntimeError):
    """东财涨跌分布数据不可用。"""


def _count(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def parse_trade_date(value) -> str | None:
    """东财 qdate（20241231 这样的整数/字符串）转 ISO 日期，非法返回 None。"""
    text = str(value or "").strip()
    if len(text) != 8 or not text.isdigit():
        return None
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def parse_fenbu(payload) -> dict | None:
    """解析东财涨跌分布响应；结构不合法或缺交易日时返回 None。"""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None
    rows = data.get("fenbu")
    if not isinstance(rows, list) or not rows:
        return None

    counts = {pct: 0 for pct in range(MIN_PCT, MAX_PCT + 1)}
    for item in rows:
        if not isinstance(item, dict) or len(item) != 1:
            continue
        key, value = next(iter(item.items()))
        try:
            pct = int(str(key).strip())
        except (TypeError, ValueError):
            continue
        if pct in counts:
            counts[pct] = _count(value)

    up = sum(count for pct, count in counts.items() if pct > 0)
    down = sum(count for pct, count in counts.items() if pct < 0)
    flat = counts[0]
    total = up + down + flat
    if total <= 0:
        return None

    as_of = parse_trade_date(data.get("qdate"))
    if as_of is None:
        return None

    return {
        "as_of": as_of,
        "updated_at": int(time.time()),
        "total": total,
        "up": up,
        "down": down,
        "flat": flat,
        "limit_up": counts[LIMIT_UP_PCT],
        "limit_down": counts[LIMIT_DOWN_PCT],
        "max_count": max(counts.values()),
        "buckets": [{"pct": pct, "count": counts[pct]} for pct in range(MIN_PCT, MAX_PCT + 1)],
    }


def fetch_fenbu() -> dict | None:
    """拉取东财全市场涨跌分布（一次请求即含各档家数）。"""
    with fetch_source("market_breadth"):
        payload = market_get(
            _URL,
            host_key=_HOST_KEY,
            params={"ut": _UT, "dpt": _DPT},
            headers=_HEADERS,
            min_interval_s=0.2,
            timeout=8,
            total_timeout=15,
            retries=1,
            parse="json",
            force_ipv4=True,
            log_label="东财涨跌分布",
        )
    return parse_fenbu(payload)


def clear_cache() -> None:
    """测试/手动刷新用：清空进程内缓存。"""
    _CACHE.clear()


def sample_minute(now: datetime | None = None) -> int | None:
    """当前北京时间对应的分钟数；不在连续竞价时段内返回 None。"""
    now = now or datetime.now(_CN_TZ)
    minute = now.hour * 60 + now.minute
    if _MORNING_MINUTES[0] <= minute <= _MORNING_MINUTES[1]:
        return minute
    if _AFTERNOON_MINUTES[0] <= minute <= _AFTERNOON_MINUTES[1]:
        return minute
    return None


def _fetch_snapshot() -> dict:
    hit = _CACHE.get("snapshot")
    if hit:
        return hit
    with _LOCK:
        hit = _CACHE.get("snapshot")
        if hit:
            return hit
        payload = fetch_fenbu()
        if payload is None:
            raise MarketBreadthUnavailable("东财涨跌分布不可用")
        _CACHE.set("snapshot", payload, _TTL)
        return payload


def record_sample(db: Session, payload: dict, now: datetime | None = None) -> bool:
    """把当日快照写入采样表（同一分钟覆盖）；非当日或非交易时段不写，失败只记日志。"""
    now = now or datetime.now(_CN_TZ)
    trade_date = str(payload.get("as_of") or "")
    if trade_date != now.date().isoformat():
        return False
    minute = sample_minute(now)
    if minute is None:
        return False
    from src.platform.persistence.models import MarketBreadthSample

    try:
        row = (
            db.query(MarketBreadthSample)
            .filter(
                MarketBreadthSample.trade_date == trade_date,
                MarketBreadthSample.minute == minute,
            )
            .first()
        )
        if row is None:
            row = MarketBreadthSample(trade_date=trade_date, minute=minute)
            db.add(row)
        for key in ("up", "down", "flat", "limit_up", "limit_down", "total"):
            setattr(row, key, int(payload.get(key) or 0))
        db.commit()
    except Exception as exc:  # noqa: BLE001 - 采样不能影响快照返回
        db.rollback()
        logger.warning("[涨跌统计] 采样写入失败: %s", exc)
        return False
    return True


def _format_minute(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def load_series(db: Session, trade_date: str) -> list[dict]:
    """某交易日的盘中采样序列（按分钟升序）；读失败按无曲线处理。"""
    from src.platform.persistence.models import MarketBreadthSample

    try:
        rows = (
            db.query(MarketBreadthSample)
            .filter(MarketBreadthSample.trade_date == trade_date)
            .order_by(MarketBreadthSample.minute.asc())
            .all()
        )
    except Exception as exc:  # noqa: BLE001 - 曲线缺失不应拖垮快照
        db.rollback()
        logger.warning("[涨跌统计] 读取采样序列失败: %s", exc)
        return []
    return [
        {
            "t": _format_minute(row.minute),
            "up": int(row.up),
            "down": int(row.down),
            "flat": int(row.flat),
            "limit_up": int(row.limit_up),
            "limit_down": int(row.limit_down),
        }
        for row in rows
    ]


def build_snapshot(db: Session | None = None) -> dict:
    """组装涨跌统计快照：涨跌家数、涨跌停家数、逐档分布与当日分时曲线。

    传入 ``db`` 时顺带落一条当分钟采样，并把该交易日的采样序列放进 ``series``。
    """
    payload = _fetch_snapshot()
    if db is None:
        return payload
    record_sample(db, payload)
    return {**payload, "series": load_series(db, str(payload.get("as_of") or ""))}
