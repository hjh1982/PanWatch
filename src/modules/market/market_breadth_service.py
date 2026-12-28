"""东财涨跌统计：全市场 A 股涨跌家数与涨跌幅分布。

口径：
- 数据源：东方财富 push2ex ``getTopicZDFenBu``（行情中心「涨跌分布」）
- 分档：-11 = 跌停、-10..-1 = 跌幅整数档、0 = 平盘、1..10 = 涨幅整数档、11 = 涨停；
  各档家数之和即全市场 A 股家数（沪深京）
- 上涨/下跌/平盘：涨跌幅 >0 / <0 / =0 的家数合计
- 涨停/跌停：取 ±11 档，与东财涨停池/跌停池的 ``tc`` 一致
"""

from __future__ import annotations

import logging
import threading
import time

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


def build_snapshot() -> dict:
    """组装涨跌统计快照：涨跌家数、涨跌停家数与逐档分布。"""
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
