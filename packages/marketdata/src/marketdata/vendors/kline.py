"""K 线 vendors:腾讯(全市场)/ Stooq(US)/ 东财(CN/HK)/ Yahoo(US/HK)。移植自 PanWatch kline_collector 抓取核。"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

from marketdata.http import market_get
from marketdata.symbol import Market, Symbol
from marketdata.types import Bar
from marketdata.vendors.base import KlineVendor

logger = logging.getLogger(__name__)

# 裸 ifzq.gtimg.cn 会按出口 IP 下发 WAF 挑战页(HTTP 501 + 一段 JS),web 子域
# 同一接口不拦,CN/HK/US 符号都实测可用,故统一走 web 子域。
_TENCENT_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
# web 子域被连续抓取触发 WAF 时(501 挑战页)换这条同构入口,同一 param 协议,
# 返回裸 JSON(无 _var= 前缀)。
_TENCENT_FALLBACK_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/fqkline/get"
# 腾讯两路都吃 WAF 挑战页时,CN 日K 最后兜底到新浪(完全不同的公司/主机)。
# 新浪口径未按前复权核验;仅在腾讯不可用时用于扫描/图表,主源恢复后自动切回。
_SINA_URL = (
    "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "CN_MarketData.getKLineData"
)
# 被 WAF / 传输失败的主机进冷却,冷却期内直接跳过,不再对挑战页白打请求。
_HOST_FAIL_UNTIL: dict[str, float] = {}
_HOST_COOLDOWN_S = 600.0
_EASTMONEY_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
_STOOQ_URL = "https://stooq.com/q/d/l/"
_YAHOO_CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{sym}"


def _days(config: dict, default: int = 60) -> int:
    try:
        return int(config.get("days") or default)
    except Exception:
        return default


# 腾讯 fqkline 对 count 有上限:实测 ≤800 正常返(800→801根),1000-2000 退化到 ~641,
# ≥3000 直接返空(0根)。上层 want 常放大到 3000(为长历史/回测),若原样透传腾讯会返 0
# → 每个标的都白白落到东财补全 → 东财一挂就没数据。故把请求 count 截到 800(取回最多)。
_TENCENT_MAX_COUNT = 800


def _parse_tencent_kline_text(text: str, tsym: str) -> list[Bar]:
    """解析腾讯 fqkline 返回:web 子域是 `kline_dayqfq={...};`,proxy 是裸 JSON。"""
    if not text:
        return []
    js = text.strip()
    if not js.startswith("{"):
        if "=" not in js:
            return []
        js = js.split("=", 1)[1].strip().rstrip(";")
    try:
        data = json.loads(js)
    except Exception:
        return []
    raw = data.get("data", {}) if isinstance(data, dict) else {}
    day = []
    if isinstance(raw, dict):
        sd = raw.get(tsym, {})
        if isinstance(sd, dict):
            day = sd.get("day") or sd.get("qfqday") or []
    elif isinstance(raw, list):
        day = raw
    out: list[Bar] = []
    for it in day or []:
        if len(it) >= 5:
            try:
                out.append(Bar(date=it[0], open=float(it[1]), close=float(it[2]),
                               high=float(it[3]), low=float(it[4]),
                               volume=float(it[5]) if len(it) > 5 else 0.0))
            except Exception:
                continue
    return out


_TENCENT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Referer": "https://gu.qq.com/",
}


def _host_available(host: str) -> bool:
    return time.monotonic() >= _HOST_FAIL_UNTIL.get(host, 0.0)


def _mark_host_failed(host: str) -> None:
    _HOST_FAIL_UNTIL[host] = time.monotonic() + _HOST_COOLDOWN_S


def _is_cn_symbol(tsym: str) -> bool:
    return tsym[:2] in ("sh", "sz", "bj")


def fetch_sina_kline_raw(cn_symbol: str, days: int) -> list[Bar]:
    """新浪日K(仅沪深京),腾讯两路都被 WAF 时的兜底。"""
    datalen = min(max(int(days or 1), 1), 1023)
    payload = market_get(
        _SINA_URL, host_key="money.finance.sina.com.cn", min_interval_s=0.3,
        params={"symbol": cn_symbol, "scale": "240", "ma": "no", "datalen": str(datalen)},
        headers=_TENCENT_HEADERS, timeout=10, retries=1, parse="json",
        log_label="新浪K线", symbol=cn_symbol,
    )
    if payload is None:
        _mark_host_failed("money.finance.sina.com.cn")
        return []
    if not isinstance(payload, list):
        return []
    out: list[Bar] = []
    for row in payload:
        try:
            out.append(Bar(date=str(row["day"]), open=float(row["open"]),
                           close=float(row["close"]), high=float(row["high"]),
                           low=float(row["low"]), volume=float(row.get("volume") or 0)))
        except Exception:
            continue
    return out


def fetch_tencent_kline_raw(tsym: str, days: int) -> list[Bar]:
    """按**原始腾讯符号**取日K(不经 Symbol 转换)。

    供指数等显式符号场景复用(sh000001/hkHSI/usDJI…;指数与个股的符号规则不同,
    必须显式传入)。个股路径请走 TencentKlineVendor。
    腾讯主备两口连续抓取会被 WAF(501 挑战页),CN 符号最后兜底新浪;
    失败主机冷却 10 分钟,冷却期内不再白打挑战页。
    """
    days = min(max(int(days or 1), 1), _TENCENT_MAX_COUNT)
    param = f"{tsym},day,,,{days},qfq"
    want = min(days, 60)
    is_cn = _is_cn_symbol(tsym)
    best: list[Bar] = []

    if _host_available("web.ifzq.gtimg.cn"):
        text = market_get(
            _TENCENT_URL, host_key="web.ifzq.gtimg.cn", min_interval_s=0.15,
            params={"param": param, "_var": "kline_dayqfq"},
            headers=_TENCENT_HEADERS,
            timeout=10, retries=2, parse="text", log_label="腾讯K线", symbol=tsym,
        )
        if text is None:
            _mark_host_failed("web.ifzq.gtimg.cn")
        best = _parse_tencent_kline_text(text, tsym)
        if best and not is_cn:
            return best
        if is_cn and len(best) >= want:
            return best

    if len(best) < want and _host_available("proxy.finance.qq.com"):
        text = market_get(
            _TENCENT_FALLBACK_URL, host_key="proxy.finance.qq.com", min_interval_s=0.15,
            params={"param": param},
            headers=_TENCENT_HEADERS,
            timeout=10, retries=1, parse="text", log_label="腾讯K线(备用)", symbol=tsym,
        )
        if text is None:
            _mark_host_failed("proxy.finance.qq.com")
        fallback = _parse_tencent_kline_text(text, tsym)
        if len(fallback) > len(best):
            best = fallback
        if best and not is_cn:
            return best
        if is_cn and len(best) >= want:
            return best

    if is_cn and len(best) < want and _host_available("money.finance.sina.com.cn"):
        sina = fetch_sina_kline_raw(tsym, days)
        if len(sina) > len(best):
            best = sina
    return best


# 腾讯美股日K必须带交易所后缀(usTSLA.OQ=纳斯达克 / usBABA.N=纽交所 / usSCHD.AM=ARCA);
# 裸 us{CODE} 只回"首日+最新"两根退化数据,错后缀只回 1 根。后缀无法从代码推断 → 依次试
# .OQ/.N/.AM/裸,根数达标即命中并进程内记忆(下次直达,不再多请求)。
_US_SUFFIX_CACHE: dict[str, str] = {}


def fetch_tencent_us_kline(code: str, days: int) -> list[Bar]:
    want = min(max(int(days or 1), 1), _TENCENT_MAX_COUNT)
    ok_threshold = min(want, 5)  # 正常历史远多于 5 根;退化响应只有 1-2 根
    cached = _US_SUFFIX_CACHE.get(code)
    suffixes = ([cached] if cached is not None else []) + [
        s for s in (".OQ", ".N", ".AM", "") if s != cached
    ]
    best: list[Bar] = []
    for suf in suffixes:
        bars = fetch_tencent_kline_raw(f"us{code}{suf}", want)
        if len(bars) >= ok_threshold:
            _US_SUFFIX_CACHE[code] = suf
            return bars
        if len(bars) > len(best):
            best = bars
    return best


class TencentKlineVendor(KlineVendor):
    name = "tencent"
    supports_markets = {"CN", "HK", "US"}

    _MAX_COUNT = _TENCENT_MAX_COUNT  # 兼容旧引用(测试/外部按类属性取)

    def fetch(self, symbols: list[Symbol], config: dict) -> list[Bar]:
        if not symbols:
            return []
        sym = symbols[0]
        if sym.market == Market.US:
            return fetch_tencent_us_kline(sym.code, _days(config))
        return fetch_tencent_kline_raw(sym.to_tencent(), _days(config))


class StooqKlineVendor(KlineVendor):
    name = "stooq"
    supports_markets = {"US"}

    def fetch(self, symbols: list[Symbol], config: dict) -> list[Bar]:
        if not symbols:
            return []
        sym = symbols[0].code.strip().lower()
        if not sym:
            return []
        text = market_get(
            _STOOQ_URL, host_key="stooq.com", params={"s": f"{sym}.us", "i": "d"},
            headers={"User-Agent": "PanWatch/1.0 (+https://github.com/)"},
            timeout=12, retries=2, parse="text", log_label="Stooq K线", symbol=sym,
        )
        if not text:
            return []
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len(lines) <= 1:
            return []
        out: list[Bar] = []
        for ln in lines[1:]:
            p = ln.split(",")
            if len(p) < 6 or not p[0] or p[0] == "Date":
                continue
            try:
                out.append(Bar(date=p[0], open=float(p[1]), close=float(p[4]),
                               high=float(p[2]), low=float(p[3]),
                               volume=float(p[5]) if p[5] else 0.0))
            except Exception:
                continue
        return out


def _em_secid(sym: Symbol) -> str:
    if sym.market == Market.HK:
        return f"116.{sym.code}"
    if sym.market == Market.US:
        return f"105.{sym.code}"
    from marketdata.symbol import _cn_exchange
    return f"{'1' if _cn_exchange(sym.code) == 'sh' else '0'}.{sym.code}"


def fetch_eastmoney_kline(secid: str, days: int) -> list[Bar]:
    """按显式 secid 取东财日K,不经个股 secid 推导规则(_em_secid)。

    供指数等显式符号场景复用(指数与个股 secid 前缀规则不同,必须显式映射)。
    """
    payload = market_get(
        _EASTMONEY_URL, host_key="push2his.eastmoney.com", min_interval_s=0.2,
        params={"secid": secid, "klt": "101", "fqt": "1",
                "lmt": str(min(max(int(days or 1), 1200), 20000)), "end": "20500101",
                "fields1": "f1,f2,f3,f4,f5,f6", "fields2": "f51,f52,f53,f54,f55,f56",
                "ut": "fa5fd1943c7b386f172d6893dbfba10b"},
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
        timeout=12, retries=1, parse="json", log_label="东财K线", symbol=secid,
    )
    raw = (payload or {}).get("data", {}).get("klines", []) if isinstance(payload, dict) else []
    out: list[Bar] = []
    for row in raw or []:
        p = str(row).split(",")
        if len(p) < 6:
            continue
        try:
            out.append(Bar(date=p[0], open=float(p[1]), close=float(p[2]),
                           high=float(p[3]), low=float(p[4]), volume=float(p[5])))
        except Exception:
            continue
    return out


class EastmoneyKlineVendor(KlineVendor):
    name = "eastmoney"
    supports_markets = {"CN", "HK"}

    def fetch(self, symbols: list[Symbol], config: dict) -> list[Bar]:
        if not symbols:
            return []
        sym = symbols[0]
        if sym.market not in (Market.CN, Market.HK):
            return []
        days = _days(config)
        return fetch_eastmoney_kline(_em_secid(sym), days)


def _yahoo_range(days: int) -> str:
    """days → Yahoo chart v8 的 range 枚举(不用 period1/period2,避免依赖当前时间)。"""
    if days <= 5:
        return "5d"
    if days <= 22:
        return "1mo"
    if days <= 66:
        return "3mo"
    if days <= 130:
        return "6mo"
    if days <= 260:
        return "1y"
    if days <= 520:
        return "2y"
    if days <= 1300:
        return "5y"
    return "max"


class YahooKlineVendor(KlineVendor):
    """Yahoo chart v8 日K,零 crumb / 零 cookie(crumb 只有 quoteSummary 基本面才需要)。"""

    name = "yahoo"
    supports_markets = {"US", "HK"}

    def fetch(self, symbols: list[Symbol], config: dict) -> list[Bar]:
        if not symbols:
            return []
        sym = symbols[0]
        if sym.market not in (Market.US, Market.HK):
            return []
        days = _days(config)
        ysym = sym.to_yfinance()
        proxy = config.get("proxy")
        payload = market_get(
            _YAHOO_CHART_URL.format(sym=ysym), host_key="query2.finance.yahoo.com",
            params={"interval": "1d", "range": _yahoo_range(days)},
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
            timeout=10, retries=2, parse="json", proxy=proxy,
            log_label="Yahoo K线", symbol=ysym,
        )
        if not isinstance(payload, dict):
            return []
        try:
            result = ((payload.get("chart") or {}).get("result")) or []
            if not result:
                return []
            r0 = result[0] or {}
            timestamps = r0.get("timestamp") or []
            indicators = r0.get("indicators") or {}
            quote = (indicators.get("quote") or [{}])[0] or {}
            adjcloses = (indicators.get("adjclose") or [{}])[0].get("adjclose") if indicators.get("adjclose") else None
        except Exception:
            return []
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []
        out: list[Bar] = []
        for i, ts in enumerate(timestamps or []):
            try:
                o = opens[i] if i < len(opens) else None
                h = highs[i] if i < len(highs) else None
                low = lows[i] if i < len(lows) else None
                c = closes[i] if i < len(closes) else None
                if o is None or h is None or low is None or c is None:
                    continue
                if adjcloses is not None and i < len(adjcloses) and adjcloses[i] is not None:
                    c = adjcloses[i]
                v = volumes[i] if i < len(volumes) and volumes[i] is not None else 0
                date = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
                out.append(Bar(date=date, open=float(o), close=float(c),
                               high=float(h), low=float(low), volume=float(v)))
            except Exception:
                continue
        if days > 0 and len(out) > days:
            out = out[-days:]
        return out
