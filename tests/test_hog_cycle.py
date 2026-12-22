"""生猪周期：农业农村部月度表解析、中国养猪网日度解析、payload 与接口。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.modules.market import hog_cycle_service as service
from src.modules.market.api import etf_shares as etf_shares_api
from src.platform.persistence.database import get_db


def table_row(index: int, label: str, value: str, mom: str = "0.1%") -> str:
    return (
        f"<tr><td>{index}</td><td>{label}</td><td>{value}</td>"
        f"<td>{mom}</td><td>0.1%</td></tr>"
    )


def monthly_page() -> str:
    rows = [
        table_row(
            1,
            "2026年3季度末能繁母猪存栏（万头）",
            "3602<br><span>（相当于调控目标的96.0%）</span>",
            "-4.7%",
        ),
        table_row(2, "2026年3季度末生猪存栏（万头）", "42533"),
        table_row(3, "2026年前3季度生猪出栏（万头）", "53739", "—"),
        table_row(4, "2026年9月份生猪定点屠宰企业屠宰量（万头）", "3986", "6.2%"),
        table_row(5, "2026年1-9月生猪定点屠宰企业屠宰量（万头）", "34075", "—"),
        table_row(6, "2026年前3季度猪肉产量（万吨）", "4508", "—"),
        table_row(7, "2026年9月份全国二元母猪销售价格（元/公斤）", "26.57"),
        table_row(8, "2026年9月份全国仔猪价格（元/公斤）", "20.51"),
        table_row(9, "2026年9月份全国生猪出场价格（元/公斤）", "11.05"),
        table_row(10, "2026年9月份全国批发市场白条猪价格（元/公斤）", "16.33"),
        table_row(11, "2026年9月份36个大中城市批发市场白条猪价格（元/公斤）", "17.34"),
        table_row(12, "2026年9月份全国生猪出场价格（元/公斤）", "—"),
    ]
    return "<html><body><table><tbody>" + "".join(rows) + "</tbody></table></body></html>"


def test_月度表解析季度与月度指标():
    rows = service.parse_month_page(monthly_page())

    assert rows == {
        "2026-09": {
            "sow": 3602,
            "hog_stock": 42533,
            "slaughter": 3986,
            "bboar_price": 26.57,
            "piglet_price": 20.51,
            "hog_price": 11.05,
            "pork_wholesale": 16.33,
        }
    }


def test_月度表忽略累计值与空值():
    rows = service.parse_month_page(monthly_page())["2026-09"]

    assert "hog_slaughter" not in rows
    assert "pork_output" not in rows
    assert rows["hog_price"] == 11.05
    assert service.parse_month_page("") == {}
    assert service.parse_month_page(None) == {}


def test_日度接口解析():
    payload = {
        "code": 200,
        "data": [
            {"pigprice": "9.23", "pricedate": "2026-11-17"},
            {"pigprice": "9.32", "pricedate": "2026-11-18"},
            {"pigprice": "", "pricedate": "2026-11-19"},
        ],
    }

    assert service.parse_daily(payload, "pigprice") == {
        "2026-11-17": 9.23,
        "2026-11-18": 9.32,
    }
    assert service.parse_daily(None, "pigprice") == {}
    assert service.parse_daily({"data": "bad"}, "pigprice") == {}


def test_猪粮比预警分级():
    assert service.ratio_level(4.5) == "一级预警"
    assert service.ratio_level(5.5) == "二级预警"
    assert service.ratio_level(7.2) == "正常"
    assert service.ratio_level(9.5) == "三级预警"
    assert service.ratio_level(10.5) == "二级预警"
    assert service.ratio_level(12.5) == "一级预警"
    assert service.ratio_level(None) is None


def test_payload序列指标与政策区间():
    months = {
        "2026-06": {
            "sow": 3780,
            "hog_stock": 43000,
            "hog_price": 11.01,
            "piglet_price": 21.91,
            "bboar_price": 26.68,
            "slaughter": 3755,
        },
        "2026-08": {
            "hog_price": 11.09,
            "piglet_price": 21.0,
            "bboar_price": 26.6,
            "slaughter": 3800,
        },
        "2026-09": {
            "sow": 3602,
            "hog_stock": 42533,
            "hog_price": 11.05,
            "piglet_price": 20.51,
            "bboar_price": 26.57,
            "slaughter": 3986,
        },
    }
    daily = {
        "hog_price": {"2026-11-17": 9.23, "2026-11-18": 9.32},
        "corn": {"2026-11-17": 2313, "2026-11-18": 2334},
    }

    payload = service.build_payload(months, daily)

    assert payload["group"] == "hogCycle"
    assert payload["group_label"] == "生猪周期"
    assert payload["dates"] == ["2026-06-30", "2026-08-31", "2026-09-30"]
    assert payload["series"]["hog_price"] == [11.01, 11.09, 11.05]
    assert payload["quarterly"] == {
        "dates": ["2026-06-30", "2026-09-30"],
        "sow": [3780, 3602],
        "hog_stock": [43000, 42533],
    }
    assert payload["daily"]["dates"] == ["2026-11-17", "2026-11-18"]
    assert payload["daily"]["ratio"] == [3.99, 3.993]
    assert payload["policy"] == {
        "normal": 3750,
        "green_low": 3450,
        "green_high": 3863,
    }
    metrics = {item["id"]: item for item in payload["metrics"]}
    assert metrics["sow"]["latest"] == 3602
    assert metrics["sow"]["prior"] == 3780
    assert metrics["sow"]["delta"] == -178
    assert metrics["sow"]["delta_pct"] == -4.709
    assert metrics["hog_price"]["delta"] == -0.04
    assert metrics["corn_hog_ratio"]["latest"] == 3.993
    assert metrics["corn_hog_ratio"]["delta"] == 0.003
    assert metrics["slaughter"]["latest"] == 3986
    assert payload["as_of"] == "2026-11-18"
    assert payload["coverage"] == {
        "trading_days": 3,
        "target": 3,
        "complete": True,
    }
    assert [source["id"] for source in payload["sources"]] == ["moa", "zhujia"]
    assert payload["sources"][0]["latest"] == "2026-09"
    assert payload["sources"][1]["latest"] == "2026-11-18"


def test_空数据不生成指标():
    payload = service.build_payload({}, {})

    assert payload["dates"] == []
    assert payload["metrics"] == []
    assert payload["quarterly"] == {"dates": [], "sow": [], "hog_stock": []}
    assert payload["daily"] == {
        "dates": [],
        "ratio": [],
        "hog_price": [],
        "corn": [],
    }
    assert payload["as_of"] is None
    assert payload["sources"][0]["start"] is None
    assert payload["sources"][1]["url"] == "https://zhujia.zhuwang.com.cn/"


def test_曲线接口转发生猪分组(monkeypatch):
    calls = []

    def fake_payload(group_id, days, *, force=False):
        calls.append((group_id, days, force))
        return {"group": group_id, "dates": [], "metrics": [], "series": {}}

    monkeypatch.setattr(service, "get_curve_payload", fake_payload)
    app = FastAPI()
    app.include_router(etf_shares_api.router, prefix="/api/etf-shares")
    app.dependency_overrides[get_db] = lambda: None

    response = TestClient(app).get("/api/etf-shares/curve?group=hogCycle&days=90")
    refresh = TestClient(app).post(
        "/api/etf-shares/refresh?group=hogCycle&days=90"
    )

    assert response.status_code == 200
    assert refresh.status_code == 200
    assert calls == [("hogCycle", 90, False), ("hogCycle", 90, True)]


def test_Mysteel文章解析能繁母猪():
    article = (
        "<html><body><p>Mysteel解读：能繁母猪持续去化</p>"
        "<p>2026年11月样本养殖场能繁母猪存栏463.9万头，环比降幅1.55%，同比降幅10.77%。</p>"
        "<p>其中规模场能繁母猪存栏449.8万头，环比下降1.62%，同比降幅10.23%。</p>"
        "</body></html>"
    )
    parsed = service.parse_mysteel_sow(
        article, title="Mysteel解读：能繁母猪持续去化", url="https://ncp.mysteel.com/a/1.html"
    )
    assert parsed["month"] == "2026-11"
    assert parsed["total"] == 463.9
    assert parsed["mom_pct"] == -1.55
    assert parsed["yoy_pct"] == -10.77
    assert parsed["scale_total"] == 449.8
    assert parsed["title"] == "Mysteel解读：能繁母猪持续去化"
    assert parsed["url"] == "https://ncp.mysteel.com/a/1.html"
    assert parsed["source"] == "上海钢联（Mysteel）"


def test_Mysteel解析上涨口径与缺失():
    assert service.parse_mysteel_sow("") is None
    assert service.parse_mysteel_sow("<p>无数据</p>") is None
    parsed = service.parse_mysteel_sow(
        "<p>2026年10月能繁母猪存栏470.2万头，环比上涨0.5%，同比增长2.1%</p>"
    )
    assert parsed["month"] == "2026-10"
    assert parsed["total"] == 470.2
    assert parsed["mom_pct"] == 0.5
    assert parsed["yoy_pct"] == 2.1
    assert parsed["scale_total"] is None


def test_Mysteel能繁加载扫描分页并缓存(monkeypatch):
    page1 = '<ul><li><span>2026-12-01</span><a href="https://ncp.mysteel.com/a/other.html" title="生猪价格周报"></a></li></ul>'
    page2 = '<ul><li><span>2026-12-04 16:26</span><a href="https://ncp.mysteel.com/a/1.html" title="Mysteel解读：能繁母猪持续去化"></a></li></ul>'
    article = "<p>2026年11月样本养殖场能繁母猪存栏463.9万头，环比降幅1.55%，同比降幅10.77%</p>"
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        if url == service._MYSTEEL_LIST_URL.format(page=1):
            return page1
        if url == service._MYSTEEL_LIST_URL.format(page=2):
            return page2
        if url == "https://ncp.mysteel.com/a/1.html":
            return article
        raise AssertionError(url)

    monkeypatch.setattr(service, "_fetch_mysteel", fake_fetch)
    parsed = service._load_mysteel_sow(force=True)
    assert parsed["total"] == 463.9
    assert parsed["url"] == "https://ncp.mysteel.com/a/1.html"
    assert fetched == [
        service._MYSTEEL_LIST_URL.format(page=1),
        service._MYSTEEL_LIST_URL.format(page=2),
        "https://ncp.mysteel.com/a/1.html",
    ]

    cached = service._load_mysteel_sow()
    assert cached == parsed
    assert len(fetched) == 3


def test_Mysteel抓取失败回退旧缓存(monkeypatch):
    previous = {"month": "2026-10", "total": 470.2, "mom_pct": -0.5, "yoy_pct": -8.0}
    service._store.set("mysteel_sow", previous, ttl_sec=-1)

    def fail(url):
        raise RuntimeError("network down")

    monkeypatch.setattr(service, "_fetch_mysteel", fail)
    assert service._load_mysteel_sow(force=True) == previous


def test_payload包含第三方能繁口径():
    third = {
        "month": "2026-11",
        "total": 463.9,
        "mom_pct": -1.55,
        "yoy_pct": -10.77,
        "scale_total": 449.8,
        "title": "Mysteel解读：能繁母猪持续去化",
        "url": "https://ncp.mysteel.com/a/1.html",
        "source": "上海钢联（Mysteel）",
    }
    payload = service.build_payload(
        {"2026-09": {"sow": 3602}},
        {"hog_price": {"2026-11-18": 9.32}, "corn": {"2026-11-18": 2334}},
        third,
    )
    assert payload["third_party"] == third
    sources = {source["id"]: source for source in payload["sources"]}
    assert sources["mysteel_sow"]["latest"] == "2026-11"
    assert sources["mysteel_sow"]["url"] == third["url"]
    assert "第三方口径" in payload["scope"]
    assert service.build_payload({}, {})["third_party"] is None
