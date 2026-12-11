"""全A股K线形态扫描：后台线程遍历沪深京A股，取最新日K判定命中的K线形态。

进程内单任务：同一时间只跑一个扫描，状态保存在内存里供前端轮询。
单次扫描输出全部形态标签（一根K线可命中多个），前端按形态筛选和计数。
为避免把数千只股票的长历史塞进 KlineCollector 的大缓存，这里直接走
marketdata 引擎取最近 60 根日K（单只约数 KB）。

抓取节奏参考 share 目录的 crawl_share_kline：**单线程串行**、每抓 50 只暂停
60 秒、单票失败短退避重试；并发突发会被腾讯/东财 WAF 挑战页挡住，串行匀速
虽然慢（全A约 2~3 小时）但能持续跑完。
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone

from src.platform.marketdata.collectors.kline_collector import (
    KLINE_PATTERNS,
    KlineData,
    _match_kline_patterns,
    get_market_data,
)
from src.platform.marketdata.collectors.market_http import fetch_source
from src.platform.marketdata.stock_list import get_stock_list

logger = logging.getLogger(__name__)

_SCAN_DAYS = 60
_MIN_BARS = 30
# share 同款节奏：串行 + 每 50 只暂停 60 秒，避免连续抓取触发 WAF
_PAUSE_EVERY = 50
_PAUSE_SECONDS = 60.0
# 单票失败多为瞬时断连：短退避重试；若连续多只都失败，由下方熔断及时收手
_ERROR_RETRIES = 3
_ERROR_RETRY_WAIT = 15.0
_BREAKER_CONSECUTIVE_ERRORS = 20

# 沪深A股 + 北交所新代码段；83/87/43 段在现有清单里混入大量新三板挂牌，
# 不可交易且会把扫描时间放大数倍，暂不纳入。
_CN_PREFIXES = ("60", "00", "30", "68")
_CN_BJ_PREFIXES = ("92",)

_LOCK = threading.Lock()
_STATE: dict | None = None
_CONSECUTIVE_ERRORS = 0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_scan_universe() -> list[dict]:
    """从本地股票清单里挑出可扫描的沪深京A股。"""
    try:
        stocks = get_stock_list()
    except Exception as exc:
        logger.warning(f"[形态扫描] 获取股票清单失败: {exc}")
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for item in stocks or []:
        if item.get("market") != "CN":
            continue
        symbol = str(item.get("symbol") or "").strip()
        if not symbol or symbol in seen:
            continue
        if symbol[:2] in _CN_PREFIXES or symbol.startswith(_CN_BJ_PREFIXES):
            seen.add(symbol)
            out.append({"symbol": symbol, "name": str(item.get("name") or symbol)})
    return out


def _fetch_scan_klines(symbol: str) -> list[KlineData]:
    """取扫描用的日K：直接走引擎拿最近 60 根，绕开 KlineCollector 的 3000 根缓存。"""
    bars = get_market_data().klines(symbol, market="CN", days=_SCAN_DAYS, min_count=_MIN_BARS)
    return [
        KlineData(date=b.date, open=b.open, close=b.close, high=b.high, low=b.low, volume=b.volume)
        for b in bars or []
    ]


def _normalize_patterns(patterns: list[str] | None) -> list[str]:
    """校验并去重扫描形态；None 表示全部，空列表视为调用错误。"""
    if patterns is None:
        return list(KLINE_PATTERNS)
    if not patterns:
        raise ValueError("请至少选择一种K线形态")
    unknown = [p for p in patterns if p not in KLINE_PATTERNS]
    if unknown:
        raise ValueError(f"不支持的K线形态: {', '.join(unknown)}")
    return list(dict.fromkeys(patterns))


def _evaluate_from_klines(
    symbol: str, klines: list[KlineData], selected: set[str] | None = None
) -> tuple[str, dict | None]:
    """返回 ('hit'|'miss'|'error', 命中项)。只保留本次选中的形态标签。"""
    if len(klines) < _MIN_BARS:
        return "error", None
    patterns = _match_kline_patterns(klines)
    if selected is not None:
        patterns = [p for p in patterns if p in selected]
    if not patterns:
        return "miss", None
    last = klines[-1]
    prev = klines[-2] if len(klines) >= 2 else None
    change_pct = None
    if prev and prev.close:
        change_pct = round((last.close - prev.close) / prev.close * 100, 2)
    return "hit", {
        "symbol": symbol,
        "market": "CN",
        "date": last.date,
        "close": round(last.close, 2),
        "change_pct": change_pct,
        "patterns": patterns,
    }


def _evaluate_symbol(
    symbol: str, selected: set[str] | None = None
) -> tuple[str, dict | None]:
    return _evaluate_from_klines(symbol, _fetch_scan_klines(symbol), selected)


def _snapshot_locked() -> dict:
    state = dict(_STATE or {})
    state["hits"] = list(state.get("hits") or [])
    state["patterns"] = list(state.get("patterns") or [])
    state["pattern_counts"] = dict(state.get("pattern_counts") or {})
    return state


def get_state() -> dict:
    with _LOCK:
        if _STATE is None:
            return {
                "id": None,
                "status": "idle",
                "total": 0,
                "scanned": 0,
                "hits": [],
                "patterns": [],
                "pattern_counts": {},
                "errors": 0,
                "started_at": None,
                "finished_at": None,
                "message": "",
            }
        return _snapshot_locked()


def _set_message(message: str) -> None:
    with _LOCK:
        if _STATE is not None and _STATE["status"] == "running":
            _STATE["message"] = message


def _record_result(symbol: str, name: str, outcome: str, hit: dict | None, stop: threading.Event) -> None:
    global _STATE, _CONSECUTIVE_ERRORS
    with _LOCK:
        if _STATE is None or _STATE["status"] != "running":
            stop.set()
            return
        _STATE["scanned"] += 1
        if outcome != "error":
            _CONSECUTIVE_ERRORS = 0
        if outcome == "hit" and hit:
            hit = {**hit, "name": name}
            _STATE["hits"].append(hit)
            counts = _STATE.setdefault("pattern_counts", {})
            for pattern in hit.get("patterns") or []:
                counts[pattern] = counts.get(pattern, 0) + 1
        elif outcome == "error":
            _STATE["errors"] += 1
            _CONSECUTIVE_ERRORS += 1
            if _CONSECUTIVE_ERRORS >= _BREAKER_CONSECUTIVE_ERRORS:
                _STATE["status"] = "failed"
                _STATE["message"] = "行情数据源不可用，扫描已中止"
                _STATE["finished_at"] = _now_iso()
                stop.set()


def _fetch_with_retry(
    symbol: str, stop: threading.Event, selected: set[str] | None
) -> tuple[str, dict | None]:
    """只有"没取到任何K线"(网络/空响应)才重试;新股历史不足属于正常结论,不重试。"""
    for attempt in range(max(1, _ERROR_RETRIES)):
        try:
            with fetch_source("spinning_scan"):
                klines = _fetch_scan_klines(symbol)
        except Exception as exc:
            logger.debug(f"[形态扫描] {symbol} 失败: {exc}")
            klines = []
        if klines or stop.is_set():
            return _evaluate_from_klines(symbol, klines, selected)
        if attempt < _ERROR_RETRIES - 1:
            wait = _ERROR_RETRY_WAIT * (attempt + 1)
            _set_message(f"数据源异常，{int(wait)} 秒后重试")
            if stop.wait(wait):
                break
    return "error", None


def _run_scan(scan_id: str, universe: list[dict], selected: set[str] | None) -> None:
    global _STATE
    stop = threading.Event()
    try:
        for index, item in enumerate(universe, 1):
            if stop.is_set():
                break
            if index > 1 and (index - 1) % _PAUSE_EVERY == 0:
                _set_message(f"防限流暂停 {int(_PAUSE_SECONDS)} 秒")
                stop.wait(_PAUSE_SECONDS)
                _set_message("")
            outcome, hit = _fetch_with_retry(str(item["symbol"]), stop, selected)
            _record_result(str(item["symbol"]), item["name"], outcome, hit, stop)
    finally:
        with _LOCK:
            if _STATE is not None and _STATE["id"] == scan_id and _STATE["status"] == "running":
                _STATE["status"] = "done"
                _STATE["message"] = ""
                _STATE["finished_at"] = _now_iso()


def start_scan(patterns: list[str] | None = None) -> dict:
    """按选定形态组合启动扫描；已有扫描在跑时直接返回当前进度。None 表示全部形态。"""
    global _STATE, _CONSECUTIVE_ERRORS
    selected_list = _normalize_patterns(patterns)
    selected = set(selected_list)

    with _LOCK:
        if _STATE is not None and _STATE["status"] == "running":
            return _snapshot_locked()

    universe = build_scan_universe()
    if not universe:
        raise RuntimeError("股票清单为空，无法扫描")

    with _LOCK:
        if _STATE is not None and _STATE["status"] == "running":
            return _snapshot_locked()
        scan_id = uuid.uuid4().hex[:12]
        _CONSECUTIVE_ERRORS = 0
        _STATE = {
            "id": scan_id,
            "status": "running",
            "total": len(universe),
            "scanned": 0,
            "hits": [],
            "patterns": selected_list,
            "pattern_counts": {},
            "errors": 0,
            "started_at": _now_iso(),
            "finished_at": None,
            "message": "",
        }
        snapshot = _snapshot_locked()

    thread = threading.Thread(
        target=_run_scan, args=(scan_id, universe, selected), daemon=True, name=f"spinning-scan-{scan_id}"
    )
    thread.start()
    logger.info(
        f"[形态扫描] 启动 {scan_id}，标的 {len(universe)} 只，形态 {len(selected_list)} 种"
    )
    return snapshot
