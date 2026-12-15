import pytest

import marketdata.vendors.kline as kv
from marketdata.symbol import Symbol
from marketdata.types import Bar


@pytest.fixture(autouse=True)
def _reset_kline_host_cooldown(monkeypatch):
    monkeypatch.setattr(kv, "_HOST_FAIL_UNTIL", {})
    yield


def test_tencent_kline_parses(monkeypatch):
    rows = [[f"2026-07-{i:02d}", "1", "3", "4", "0.5", "100"] for i in range(1, 31)]
    rows += [[f"2026-08-{i:02d}", "3", "5", "6", "2", "200"] for i in range(1, 31)]
    js = 'kline_dayqfq=' + __import__("json").dumps({"data": {"sh600519": {"day": rows}}}) + ";"

    def fake_get(url, **kwargs):
        assert url == "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        assert kwargs["host_key"] == "web.ifzq.gtimg.cn"
        return js

    monkeypatch.setattr(kv, "market_get", fake_get)
    out = kv.TencentKlineVendor().fetch([Symbol.parse("600519")], {"days": 60})
    assert len(out) == 60 and isinstance(out[0], Bar)
    assert out[0].date == "2026-07-01" and out[0].close == 3.0 and out[-1].volume == 200.0


def test_tencent_kline_falls_back_to_proxy_host_when_waf(monkeypatch):
    """主口被 WAF(返空)→ 换 proxy 同构口,裸 JSON 也要能解析。"""
    import json as _j

    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        if url == kv._TENCENT_FALLBACK_URL:
            return _j.dumps({"data": {"sh600900": {"qfqday": [
                ["2026-07-01", "1", "3", "4", "0.5", "100"]]}}})
        return None  # 主口 501 挑战页 → market_get 返回 None

    monkeypatch.setattr(kv, "market_get", fake_get)
    out = kv.fetch_tencent_kline_raw("sh600900", 60)
    # 主口 None → 冷却;备用口 1 根 <60 → 再兜底新浪(fake 返回非 list → 空)
    assert calls[:2] == [kv._TENCENT_URL, kv._TENCENT_FALLBACK_URL]
    assert kv._HOST_FAIL_UNTIL.get("web.ifzq.gtimg.cn", 0) > 0
    assert len(out) == 1 and out[0].close == 3.0 and out[0].volume == 100.0


def test_tencent_kline_skips_primary_during_waf_cooldown(monkeypatch):
    """主口冷却期内直接走备用口,不再对 WAF 挑战页白打请求。"""
    import time as _t

    monkeypatch.setattr(kv, "_HOST_FAIL_UNTIL", {"web.ifzq.gtimg.cn": _t.monotonic() + 60})
    rows = [[f"2026-07-{i:02d}", "1", "3", "4", "0.5", "100"] for i in range(1, 31)]
    rows += [[f"2026-08-{i:02d}", "3", "5", "6", "2", "200"] for i in range(1, 31)]
    proxy_js = __import__("json").dumps({"data": {"sh600900": {"qfqday": rows}}})
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return proxy_js

    monkeypatch.setattr(kv, "market_get", fake_get)
    out = kv.fetch_tencent_kline_raw("sh600900", 60)
    assert calls == [kv._TENCENT_FALLBACK_URL]
    assert len(out) == 60


def test_tencent_kline_falls_back_to_sina_for_cn(monkeypatch):
    """腾讯两路都被 WAF → CN 日K 兜底新浪(不同公司/主机)。"""
    import time as _t

    monkeypatch.setattr(kv, "_HOST_FAIL_UNTIL", {
        "web.ifzq.gtimg.cn": _t.monotonic() + 60,
        "proxy.finance.qq.com": _t.monotonic() + 60,
    })
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return [{"day": f"2026-07-{i:02d}", "open": "1", "high": "4",
                 "low": "0.5", "close": "3", "volume": "100"} for i in range(1, 31)]

    monkeypatch.setattr(kv, "market_get", fake_get)
    out = kv.fetch_tencent_kline_raw("sh600900", 60)
    assert calls == [kv._SINA_URL]
    assert len(out) == 30 and out[0].close == 3.0

    # 港股符号不走新浪兜底
    calls.clear()
    assert kv.fetch_tencent_kline_raw("hkHSI", 60) == []
    assert calls == []


def test_eastmoney_kline_parses(monkeypatch):
    payload = {"data": {"klines": ["2026-07-01,1,3,4,0.5,100", "2026-07-02,3,5,6,2,200"]}}
    monkeypatch.setattr(kv, "market_get", lambda *a, **k: payload)
    out = kv.EastmoneyKlineVendor().fetch([Symbol.parse("600519")], {"days": 60})
    assert len(out) == 2 and out[1].high == 6.0


def test_stooq_kline_parses(monkeypatch):
    csv = "Date,Open,High,Low,Close,Volume\n2026-07-01,1,4,0.5,3,100\n2026-07-02,3,6,2,5,200\n"
    monkeypatch.setattr(kv, "market_get", lambda *a, **k: csv)
    out = kv.StooqKlineVendor().fetch([Symbol.parse("AAPL")], {})
    assert len(out) == 2 and out[0].close == 3.0 and out[1].close == 5.0


def test_tencent_us_kline_resolves_exchange_suffix(monkeypatch):
    """腾讯美股日K:裸符号只回退化数据(2根)→ 自动试 .OQ/.N 后缀并记忆命中,二次直达。"""
    import json as _j

    kv._US_SUFFIX_CACHE.clear()
    calls = []

    def fake(url, **k):
        param = k["params"]["param"]
        calls.append(param)
        tsym = param.split(",")[0]
        if tsym == "usBABA.N":  # 纽交所后缀才是对的
            days = [[f"2026-07-{i:02d}", "1", "2", "3", "0.5", "10"] for i in range(1, 11)]
        elif tsym in ("usBABA.OQ", "usBABA"):  # 错后缀/裸符号 → 退化 2 根
            days = [["2011-06-02", "1", "2", "3", "0.5", "10"],
                    ["2026-07-31", "1", "2", "3", "0.5", "10"]]
        else:
            days = []
        return "k=" + _j.dumps({"data": {tsym: {"day": days}}})

    monkeypatch.setattr(kv, "market_get", fake)
    v = kv.TencentKlineVendor()
    out = v.fetch([Symbol.parse("BABA", market="US")], {"days": 30})
    assert len(out) == 10
    assert calls[0].startswith("usBABA.OQ")  # 先试纳斯达克
    assert kv._US_SUFFIX_CACHE.get("BABA") == ".N"

    calls.clear()
    out2 = v.fetch([Symbol.parse("BABA", market="US")], {"days": 30})
    assert len(out2) == 10 and len(calls) == 1  # 记忆后缀后一次请求直达
    kv._US_SUFFIX_CACHE.clear()


def test_tencent_us_etf_kline_resolves_arca_suffix(monkeypatch):
    """ARCA 挂牌的 ETF(SCHD/VYM 等)只有 .AM 后缀回完整历史。"""
    import json as _j

    kv._US_SUFFIX_CACHE.clear()
    calls = []

    def fake(url, **k):
        tsym = k["params"]["param"].split(",")[0]
        calls.append(tsym)
        if tsym == "usSCHD.AM":
            days = [[f"2026-07-{i:02d}", "1", "2", "3", "0.5", "10"] for i in range(1, 11)]
        else:
            days = [["2011-06-02", "1", "2", "3", "0.5", "10"],
                    ["2026-07-31", "1", "2", "3", "0.5", "10"]]
        return "k=" + _j.dumps({"data": {tsym: {"day": days}}})

    monkeypatch.setattr(kv, "market_get", fake)
    out = kv.fetch_tencent_us_kline("SCHD", 30)
    assert len(out) == 10
    assert calls == ["usSCHD.OQ", "usSCHD.N", "usSCHD.AM"]
    assert kv._US_SUFFIX_CACHE.get("SCHD") == ".AM"


def test_tencent_etf_kline_resolves_amex_and_caches_suffix(monkeypatch):
    kv._US_SUFFIX_CACHE.clear()
    calls = []
    bars = [Bar(date=f"2026-07-{i:02d}", open=1, close=2, high=3, low=1, volume=10) for i in range(1, 11)]
    def fetch(symbol, days):
        calls.append(symbol)
        return bars if symbol == "usSPY.AM" else bars[:1]
    monkeypatch.setattr(kv, "fetch_tencent_kline_raw", fetch)
    vendor = kv.TencentKlineVendor()
    assert len(vendor.fetch([Symbol.parse("SPY", "US")], {"days": 30})) == 10
    assert calls == ["usSPY.OQ", "usSPY.N", "usSPY.AM"]
    calls.clear()
    assert len(vendor.fetch([Symbol.parse("SPY", "US")], {"days": 30})) == 10
    assert calls == ["usSPY.AM"]
    kv._US_SUFFIX_CACHE.clear()
