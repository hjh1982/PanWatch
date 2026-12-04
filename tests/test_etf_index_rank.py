"""跟踪指数涨跌榜:ETF之家列表抓取、按指数聚合、东财页面解析与路由。"""
import asyncio
from urllib.parse import quote

import pytest

import src.modules.market.api.discovery as discovery
import src.modules.market.etf_index_rank_service as svc


@pytest.fixture(autouse=True)
def _clear_link_cache():
    svc._link_cache.clear()
    yield
    svc._link_cache.clear()


def _stub_urls(monkeypatch):
    monkeypatch.setattr(
        svc,
        "resolve_index_urls",
        lambda names: {name: f"https://quote.eastmoney.com/unify/r/2.{name}" for name in names},
    )


def _row(code, index, rate, *, close=1.0, scale=10.0):
    return {"code": code, "name": f"ETF{code}", "index": index, "rate": rate, "close": close, "scale": scale}


def _payload(items):
    return {"status": 0, "count": len(items), "rows": {"item": items}}


def test_collect_uses_median_and_skips_invalid_rows(monkeypatch):
    rows = [
        _row("A1", "甲指数", 10010),
        _row("A2", "甲指数", 10020),
        _row("A3", "甲指数", 10990),
        _row("A4", "甲指数", 10100, close=None),  # 停牌:不参与
        _row("B1", "乙指数", 9980),
        _row("B2", "乙指数", 9970),
        _row("C1", "丙指数", 10000),
        _row("D1", "", 10500),  # 无跟踪指数
        _row("A1", "甲指数", 11200),  # 重复代码
    ]
    captured = []

    def fake_get(url, *, params=None, **kwargs):
        captured.append(params.get("page"))
        return _payload(rows)

    monkeypatch.setattr(svc, "market_get", fake_get)
    _stub_urls(monkeypatch)
    out = svc.fetch_index_rank(limit=10)

    assert captured == [1]
    assert out["index_count"] == 3
    assert out["etf_count"] == 6
    assert out["gainers"] == [
        {
            "index": "甲指数",
            "change_pct": 0.2,
            "etf_count": 3,
            "url": "https://quote.eastmoney.com/unify/r/2.甲指数",
        }
    ]
    assert out["losers"] == [
        {
            "index": "乙指数",
            "change_pct": -0.25,
            "etf_count": 2,
            "url": "https://quote.eastmoney.com/unify/r/2.乙指数",
        }
    ]
    assert all(x["index"] != "丙指数" for x in out["gainers"] + out["losers"])


def test_fetch_paginates_until_short_page(monkeypatch):
    monkeypatch.setattr(svc, "_PAGE_SIZE", 2)
    pages = {
        1: [_row("A1", "甲指数", 10010), _row("A2", "乙指数", 10020)],
        2: [_row("B1", "丙指数", 10030)],
    }
    calls = []

    def fake_get(url, *, params=None, **kwargs):
        page = params.get("page")
        calls.append(page)
        return _payload(pages.get(page, []))

    monkeypatch.setattr(svc, "market_get", fake_get)
    _stub_urls(monkeypatch)
    out = svc.fetch_index_rank(limit=10)

    assert calls == [1, 2]
    assert out["index_count"] == 3


def test_fetch_raises_when_source_unavailable(monkeypatch):
    monkeypatch.setattr(svc, "market_get", lambda *a, **k: None)
    try:
        svc.fetch_index_rank()
    except svc.EtfIndexRankError:
        pass
    else:
        raise AssertionError("expected EtfIndexRankError")


def test_fetch_index_etfs_filters_sorts_and_skips_invalid(monkeypatch):
    rows = [
        _row("A1", "甲指数", 10010, scale=5),
        _row("A2", "甲指数", 9980, scale=30),
        _row("A3", "甲指数", 10100, close=None),  # 停牌:不展示
        _row("A4", "甲指数", None),  # 无涨幅
        _row("A1", "甲指数", 10500, scale=99),  # 重复代码
        _row("B1", "乙指数", 10000, scale=100),
        _row("C1", "", 10000),
    ]
    monkeypatch.setattr(svc, "market_get", lambda *a, **k: _payload(rows))

    out = svc.fetch_index_etfs(" 甲指数 ")

    assert out == {
        "index": "甲指数",
        "items": [
            {"code": "A2", "name": "ETFA2", "change_pct": -0.2},
            {"code": "A1", "name": "ETFA1", "change_pct": 0.1},
        ],
        "count": 2,
    }


def test_fetch_index_etfs_requires_name_and_source(monkeypatch):
    monkeypatch.setattr(svc, "market_get", lambda *a, **k: _payload([]))
    for index in ("  ", "甲指数"):
        try:
            svc.fetch_index_etfs(index)
        except svc.EtfIndexRankError:
            continue
        raise AssertionError(f"expected EtfIndexRankError for {index!r}")


def test_etfs_route_filters_and_caches(monkeypatch):
    discovery._cache.clear()
    calls = []

    def fake_fetch(index):
        calls.append(index)
        return {
            "index": index,
            "items": [{"code": "159995", "name": "芯片ETF华夏", "change_pct": 1.3}],
            "count": 1,
        }

    monkeypatch.setattr(discovery.etf_index_rank_service, "fetch_index_etfs", fake_fetch)

    first = asyncio.run(discovery.get_etf_index_etfs(index=" 芯片指数 "))
    second = asyncio.run(discovery.get_etf_index_etfs(index="芯片指数"))

    assert first["index"] == "芯片指数"
    assert second is first
    assert calls == ["芯片指数"]


def test_etfs_route_requires_index(monkeypatch):
    discovery._cache.clear()
    try:
        asyncio.run(discovery.get_etf_index_etfs(index="  "))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 400
        assert getattr(exc, "detail", {}).get("code") == "etf_index_required"
    else:
        raise AssertionError("expected 400")


def test_etfs_route_maps_failures_to_503(monkeypatch):
    discovery._cache.clear()

    def fake_fetch(index):
        raise RuntimeError("boom")

    monkeypatch.setattr(discovery.etf_index_rank_service, "fetch_index_etfs", fake_fetch)
    try:
        asyncio.run(discovery.get_etf_index_etfs(index="甲指数"))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 503
        assert getattr(exc, "detail", {}).get("code") == "etf_index_etfs_unavailable"
    else:
        raise AssertionError("expected 503")


def _search_payload(rows):
    return {"code": "0", "result": rows}


def _index_row(code, short, *, market=2, type_name="指数"):
    return {"code": code, "shortName": short, "market": market, "securityTypeName": type_name}


def test_pick_index_prefers_exact_match_and_ignores_funds():
    payload = _search_payload(
        [
            _index_row("931743", "半导体材料设备"),
            _index_row("950125", "科创半导体材料设备"),
            _index_row("512480", "半导体ETF国联安", type_name="基金"),
        ]
    )
    assert svc._pick_index(payload, ("半导体材料设备",))["code"] == "931743"
    assert svc._pick_index(payload, ("科创半导体材料设备",))["code"] == "950125"
    assert svc._pick_index(payload, ("TMT150",)) is None


def test_pick_index_accepts_name_after_stripping_currency_suffix():
    payload = _search_payload([_index_row("990001", "中华半导体芯片")])
    assert svc._pick_index(payload, ("中华半导体人民币", "中华半导体"))["code"] == "990001"


def test_pick_index_rejects_unrelated_containment_prefix():
    payload = _search_payload([_index_row("CSPSADRP", "标普中国A股红利机会指数")])
    assert svc._pick_index(payload, ("标普中国A股大盘红利低波50",)) is None


def test_lookup_index_url_uses_unify_then_bing_fallback(monkeypatch):
    def fake_get(url, *, params=None, **kwargs):
        if params and params.get("keyword") == "国证芯片":
            return _search_payload([_index_row("980017", "国证芯片", market=0)])
        return _search_payload([])

    monkeypatch.setattr(svc, "market_get", fake_get)

    assert (
        svc._lookup_index_url("国证芯片指数")
        == "https://quote.eastmoney.com/unify/r/0.980017"
    )
    assert (
        svc._lookup_index_url("TMT150指数")
        == f"https://cn.bing.com/search?q={quote('TMT150指数')}"
    )


def test_lookup_index_url_uses_official_override_for_sp_index():
    assert (
        svc._lookup_index_url("标普中国A股大盘红利低波50指数")
        == "https://www.spglobal.com/spdji/zh/indices/dividends-factors/"
        "sp-china-a-share-largecap-low-volatility-high-dividend-50-index/"
    )


def test_lookup_index_url_resolves_cni_index_official_page(monkeypatch):
    calls = []

    def fake_get(url, *, params=None, data=None, method="GET", **kwargs):
        if url == svc._CNI_SEARCH_URL:
            calls.append((method, data))
            return {
                "code": 200,
                "data": {
                    "rows": [
                        {
                            "indexcode": "CN5075",
                            "indexname": "国证信创",
                            "indexfullcname": "国证信息技术创新主题指数",
                        }
                    ]
                },
            }
        return _search_payload([])

    monkeypatch.setattr(svc, "market_get", fake_get)

    assert (
        svc._lookup_index_url("国证信创指数")
        == "https://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode=CN5075"
    )
    assert calls == [("POST", {"content": "国证信创", "rows": "20", "pageNum": "1"})]


def test_lookup_index_url_falls_back_when_only_unrelated_index_returned(monkeypatch):
    def fake_get(url, *, params=None, **kwargs):
        if url == svc._CNI_SEARCH_URL:
            return {
                "code": 200,
                "data": {"rows": [{"indexcode": "CN0001", "indexname": "国证红利低波50"}]},
            }
        return _search_payload([_index_row("CSPSADRP", "标普中国A股红利机会指数", market=166)])

    monkeypatch.setattr(svc, "market_get", fake_get)

    name = "海外红利低波50指数"
    assert svc._lookup_index_url(name) == f"https://cn.bing.com/search?q={quote(name)}"


def test_resolve_index_urls_caches_and_dedupes(monkeypatch):
    calls = []

    def fake_lookup(name):
        calls.append(name)
        return f"https://x/{name}"

    monkeypatch.setattr(svc, "_lookup_index_url", fake_lookup)

    first = svc.resolve_index_urls(["甲指数", "甲指数", "乙指数"])
    second = svc.resolve_index_urls(["甲指数", "乙指数"])

    assert first == {"甲指数": "https://x/甲指数", "乙指数": "https://x/乙指数"}
    assert second == first
    assert sorted(calls) == ["乙指数", "甲指数"]


def _route(monkeypatch, *, payload=None, exc=None):
    discovery._cache.clear()
    calls = []

    def fake_fetch(limit):
        calls.append(limit)
        if exc is not None:
            raise exc
        return payload

    monkeypatch.setattr(discovery.etf_index_rank_service, "fetch_index_rank", fake_fetch)
    return calls


def test_route_returns_payload_and_caches(monkeypatch):
    payload = {
        "gainers": [{"index": "甲指数", "change_pct": 1.2, "etf_count": 2}],
        "losers": [],
        "index_count": 3,
        "etf_count": 8,
    }
    calls = _route(monkeypatch, payload=payload)

    first = asyncio.run(discovery.get_etf_index_rank(limit=10))
    second = asyncio.run(discovery.get_etf_index_rank(limit=10))

    assert first == payload
    assert second is first
    assert calls == [10]


def test_route_clamps_limit(monkeypatch):
    calls = _route(monkeypatch, payload={"gainers": [], "losers": []})
    asyncio.run(discovery.get_etf_index_rank(limit=0))
    asyncio.run(discovery.get_etf_index_rank(limit=99))
    assert calls == [1, 20]


def test_route_maps_failures_to_503(monkeypatch):
    _route(monkeypatch, exc=RuntimeError("boom"))
    try:
        asyncio.run(discovery.get_etf_index_rank(limit=10))
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 503
        assert getattr(exc, "detail", {}).get("code") == "etf_index_rank_unavailable"
    else:
        raise AssertionError("expected 503")
