"""异动板块云图：东财概念板块按盘中异动强度排名，并下钻到成分股。

口径：
- 板块池：东方财富概念板块（m:90+t:3），剔除指数成分/统计/资金风格类伪概念
- 硬门槛：板块成交额 >= 3 亿、涨跌家数 >= 6 只
- 异动分（0-100）= 45%·|涨跌幅|/12% + 20%·|涨速|/3% + 25%·|主力净占比|/25% + 10%·涨跌家数失衡
- 排名：按异动分取前 N（默认 16，最多 24）；方向可选 全部 / 拉升 / 跳水
- 成分股：按流通市值降序取前 60 只；面积=流通市值/成交额，颜色=涨跌幅
"""

from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from src.modules.market.mainline_service import is_noise_board
from src.platform.marketdata.collectors.market_http import TTLCache, fetch_source, market_get

logger = logging.getLogger(__name__)

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_HEADERS = {"User-Agent": _UA, "Referer": "https://quote.eastmoney.com/"}
_UT = "8dec03ba335b81bf4ebdf7b29ec27d15"

# 东财 push2 家族；80.push2delay 在部分网络下比 push2 更稳。
_HOST_BASES = (
    "http://80.push2delay.eastmoney.com/api/qt/clist/get",
    "https://push2.eastmoney.com/api/qt/clist/get",
)
_THROTTLE_KEY = "push2delay.eastmoney.com"

_BOARD_FIELDS = "f2,f3,f6,f12,f14,f20,f21,f22,f62,f104,f105,f128,f136"
_STOCK_FIELDS = "f2,f3,f4,f6,f8,f12,f14,f20,f21,f62"

MIN_AMOUNT = 3e8
MIN_BREADTH = 6
DEFAULT_LIMIT = 16
MIN_LIMIT = 1
MAX_LIMIT = 24
STOCKS_PER_BOARD = 60
DIRECTIONS = ("all", "up", "down")

# 异动分权重与封顶阈值
WEIGHT_PCT = 0.45
WEIGHT_SPEED = 0.20
WEIGHT_MAIN = 0.25
WEIGHT_BREADTH = 0.10
CAP_PCT = 12.0
CAP_SPEED = 3.0
CAP_MAIN_RATIO = 25.0

_QUOTES_TTL = 25.0
_STOCKS_TTL = 120.0
_SNAPSHOT_TTL = 60.0
_CACHE = TTLCache(default_ttl_sec=_SNAPSHOT_TTL, max_size=128)
_BUILD_LOCK = threading.Lock()


class AnomalyBoardUnavailable(RuntimeError):
    """东财概念板块行情不可用。"""


def _num(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        n = float(value)
        return n if n == n else None
    text = str(value).strip()
    if not text or text in ("-", "--", "null", "None"):
        return None
    try:
        n = float(text)
    except (TypeError, ValueError):
        return None
    return n if n == n else None


def _text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in ("-", "--", "null", "None"):
        return None
    return text


def _build_url(base: str, params: dict[str, str]) -> str:
    # 手工拼接查询串：fs 里的 '+' 与 ':' 保持原样，和东财页面请求一致。
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"{base}?{query}"


def _clist_get(params: dict[str, str], *, label: str, min_interval_s: float = 0.12) -> dict | None:
    for base in _HOST_BASES:
        payload = market_get(
            _build_url(base, params),
            host_key=_THROTTLE_KEY,
            headers=_HEADERS,
            min_interval_s=min_interval_s,
            timeout=6,
            total_timeout=12,
            retries=1,
            parse="json",
            force_ipv4=True,
            log_label=label,
        )
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            return payload
    return None


def parse_board_payload(payload) -> list[dict]:
    """解析东财概念板块 clist（含行情字段），保留原始板块（不下结论）。"""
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
        if not re.fullmatch(r"BK\d{4}", code) or not name:
            continue
        rows.append(
            {
                "code": code,
                "name": name,
                "change_pct": _num(item.get("f3")),
                "speed": _num(item.get("f22")),
                "amount": _num(item.get("f6")),
                "float_market_value": _num(item.get("f21")),
                "total_market_value": _num(item.get("f20")),
                "main_inflow": _num(item.get("f62")),
                "up": int(_num(item.get("f104")) or 0),
                "down": int(_num(item.get("f105")) or 0),
                "lead_stock": _text(item.get("f128")),
                "lead_pct": _num(item.get("f136")),
            }
        )
    return rows


def parse_stock_payload(payload) -> dict:
    """解析板块成分股 clist：返回 {stocks, total}，坏行丢弃。"""
    if not isinstance(payload, dict):
        return {"stocks": [], "total": 0}
    data = payload.get("data")
    if not isinstance(data, dict):
        return {"stocks": [], "total": 0}
    diff = data.get("diff")
    if isinstance(diff, dict):
        diff = list(diff.values())
    if not isinstance(diff, list):
        return {"stocks": [], "total": 0}
    stocks: list[dict] = []
    for item in diff:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("f12") or "").strip()
        name = str(item.get("f14") or "").strip()
        if not symbol or not name:
            continue
        stocks.append(
            {
                "symbol": symbol,
                "market": "CN",
                "name": name,
                "price": _num(item.get("f2")),
                "change_pct": _num(item.get("f3")),
                "change_amount": _num(item.get("f4")),
                "amount": _num(item.get("f6")),
                "turnover_rate": _num(item.get("f8")),
                "total_market_value": _num(item.get("f20")),
                "float_market_value": _num(item.get("f21")),
                "main_inflow": _num(item.get("f62")),
            }
        )
    total = int(_num(data.get("total")) or len(stocks))
    return {"stocks": stocks, "total": max(total, len(stocks))}


def main_ratio_of(board: dict) -> float:
    """主力净占比（%）：主力净流入 / 成交额。"""
    amount = board.get("amount") or 0
    main = board.get("main_inflow") or 0
    return abs(main) / amount * 100 if amount > 0 else 0.0


def score_board(board: dict) -> dict:
    """异动分（0-100）与四个分项（各分项归一后按权重加权，合计 0-1）。"""
    pct = abs(board.get("change_pct") or 0)
    speed = abs(board.get("speed") or 0)
    main_ratio = main_ratio_of(board)
    up = board.get("up") or 0
    down = board.get("down") or 0
    breadth = abs(up - down) / (up + down) if (up + down) > 0 else 0.0
    parts = {
        "pct": WEIGHT_PCT * min(pct, CAP_PCT) / CAP_PCT,
        "speed": WEIGHT_SPEED * min(speed, CAP_SPEED) / CAP_SPEED,
        "main": WEIGHT_MAIN * min(main_ratio, CAP_MAIN_RATIO) / CAP_MAIN_RATIO,
        "breadth": WEIGHT_BREADTH * breadth,
    }
    total = sum(parts.values())
    return {
        "score": round(total * 100, 1),
        "parts": {key: round(value, 4) for key, value in parts.items()},
        "main_ratio": round(main_ratio, 2),
    }


def normalize_direction(direction: str | None) -> str:
    value = (direction or "all").strip().lower()
    return value if value in DIRECTIONS else "all"


def clamp_limit(limit: int | None) -> int:
    try:
        value = int(limit if limit is not None else DEFAULT_LIMIT)
    except (TypeError, ValueError):
        value = DEFAULT_LIMIT
    return max(MIN_LIMIT, min(value, MAX_LIMIT))


def select_boards(
    rows: list[dict], *, direction: str = "all", limit: int = DEFAULT_LIMIT
) -> tuple[list[dict], dict]:
    """按硬门槛筛题材板块，再按异动分排序取前 N；返回 (入选板块, 统计)。"""
    direction = normalize_direction(direction)
    limit = clamp_limit(limit)
    theme_boards = 0
    eligible = 0
    up_boards = 0
    down_boards = 0
    candidates: list[dict] = []
    for row in rows:
        name = row.get("name") or ""
        if is_noise_board(name):
            continue
        theme_boards += 1
        amount = row.get("amount") or 0
        breadth = (row.get("up") or 0) + (row.get("down") or 0)
        pct = row.get("change_pct")
        if amount < MIN_AMOUNT or breadth < MIN_BREADTH or pct is None:
            continue
        eligible += 1
        if pct > 0:
            up_boards += 1
        elif pct < 0:
            down_boards += 1
        if direction == "up" and pct <= 0:
            continue
        if direction == "down" and pct >= 0:
            continue
        scored = dict(row)
        scored.update(score_board(row))
        candidates.append(scored)
    candidates.sort(key=lambda b: (-b["score"], -(b.get("amount") or 0)))
    selected = candidates[:limit]
    stats = {
        "total_boards": len(rows),
        "theme_boards": theme_boards,
        "eligible": eligible,
        "matched": len(candidates),
        "selected": len(selected),
        "up_boards": up_boards,
        "down_boards": down_boards,
    }
    return selected, stats


def fetch_board_quotes() -> list[dict]:
    """拉取东财全部概念板块行情（含涨速/主力净流入/涨跌家数/领涨股）。"""
    with fetch_source("anomaly_boards"):
        payload = _clist_get(
            {
                "pn": "1",
                "pz": "1000",
                "po": "1",
                "np": "1",
                "fltt": "2",
                "invt": "2",
                "fid": "f3",
                "fs": "m:90+t:3+f:!50",
                "fields": _BOARD_FIELDS,
                "ut": _UT,
            },
            label="东财概念板块行情",
            min_interval_s=0.25,
        )
    if not payload:
        return []
    return parse_board_payload(payload)


def fetch_board_stocks(code: str, *, limit: int = STOCKS_PER_BOARD) -> dict:
    """拉取某概念板块成分股：按流通市值降序取前 limit 只。"""
    with fetch_source("anomaly_boards"):
        payload = _clist_get(
            {
                "pn": "1",
                "pz": str(max(1, limit)),
                "po": "1",
                "np": "1",
                "fltt": "2",
                "invt": "2",
                "fid": "f21",
                "fs": f"b:{code}+f:!50",
                "fields": _STOCK_FIELDS,
                "ut": _UT,
            },
            label=f"东财概念成分股 {code}",
        )
    if not payload:
        return {"stocks": [], "total": 0}
    return parse_stock_payload(payload)


def _load_board_quotes() -> dict | None:
    hit = _CACHE.get("quotes")
    if hit:
        return hit
    rows = fetch_board_quotes()
    if not rows:
        return None
    data = {"rows": rows, "as_of": int(time.time())}
    _CACHE.set("quotes", data, _QUOTES_TTL)
    return data


def _load_board_stocks(code: str) -> dict:
    key = f"stocks:{code}"
    hit = _CACHE.get(key)
    if hit:
        return hit
    data = fetch_board_stocks(code)
    if data["stocks"]:
        _CACHE.set(key, data, _STOCKS_TTL)
    return data


def clear_cache() -> None:
    """测试/手动刷新用：清空进程内缓存。"""
    _CACHE.clear()


def build_snapshot(*, limit: int = DEFAULT_LIMIT, direction: str = "all") -> dict:
    """组装异动板块云图快照：入选板块 + 各自成分股 + 统计。"""
    limit = clamp_limit(limit)
    direction = normalize_direction(direction)
    key = f"snapshot:{direction}:{limit}"
    hit = _CACHE.get(key)
    if hit:
        return hit
    with _BUILD_LOCK:
        hit = _CACHE.get(key)
        if hit:
            return hit
        quotes = _load_board_quotes()
        if not quotes:
            raise AnomalyBoardUnavailable("东财概念板块行情不可用")
        selected, counts = select_boards(quotes["rows"], direction=direction, limit=limit)
        stocks_by_code: dict[str, dict] = {}
        if selected:
            with ThreadPoolExecutor(max_workers=min(4, len(selected))) as pool:
                futures = {pool.submit(_load_board_stocks, b["code"]): b["code"] for b in selected}
                for future in as_completed(futures):
                    code = futures[future]
                    try:
                        stocks_by_code[code] = future.result()
                    except Exception as exc:  # 单个板块失败不影响整张图
                        logger.warning(f"anomaly board stocks failed {code}: {exc!r}")
                        stocks_by_code[code] = {"stocks": [], "total": 0}
        groups: list[dict] = []
        for board in selected:
            res = stocks_by_code.get(board["code"]) or {"stocks": [], "total": 0}
            stocks = res["stocks"]
            groups.append(
                {
                    "code": board["code"],
                    "name": board["name"],
                    "change_pct": board.get("change_pct"),
                    "speed": board.get("speed"),
                    "amount": board.get("amount"),
                    "float_market_value": board.get("float_market_value"),
                    "total_market_value": board.get("total_market_value"),
                    "main_inflow": board.get("main_inflow"),
                    "main_ratio": board.get("main_ratio"),
                    "up": board.get("up") or 0,
                    "down": board.get("down") or 0,
                    "lead_stock": board.get("lead_stock"),
                    "lead_pct": board.get("lead_pct"),
                    "score": board.get("score"),
                    "parts": board.get("parts"),
                    "stock_total": res["total"] or len(stocks),
                    "stocks": stocks,
                }
            )
        payload = {
            "groups": groups,
            "stats": {
                "direction": direction,
                "limit": limit,
                "as_of": quotes["as_of"],
                "min_amount": MIN_AMOUNT,
                "stocks_per_board": STOCKS_PER_BOARD,
                **counts,
            },
        }
        _CACHE.set(key, payload, _SNAPSHOT_TTL)
        return payload
