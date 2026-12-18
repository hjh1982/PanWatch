"""内存与算力服务：纯解析器、合成指数与快照变化计算测试（不依赖网络）。"""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

from src.modules.market import memory_compute_service as svc


def _cfm_table_rows(rows: list[list[str]]) -> str:
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr><th>产品</th><th>当前价</th><th>涨跌额</th><th>涨跌幅</th><th>前收盘</th><th>日高点</th><th>日低点</th></tr></thead><tbody>{body}</tbody></table>"


def test_解析CFM主页表格与指数():
    html = (
        "Flash Wafer $ 2026-12-16 18:00"
        + _cfm_table_rows(
            [
                ["产品", "当前价", "涨跌额", "涨跌幅", "前收盘", "日高点", "日低点"],
                ["1Tb TLC", "$29.00", "$0.00", "0.00%", "$29.00", "$29.50", "$28.50"],
                ["512Gb TLC", "$14.00", "$0.50", "3.70%", "$13.50", "$14.20", "$13.60"],
            ]
        )
        + "DDR颗粒 2026-12-15 11:00"
        + _cfm_table_rows(
            [
                ["DDR5 16Gb Major", "$46.00", "$0.00", "0.00%", "$46.00", "$48.00", "$44.00"],
            ]
        )
        + "服务器内存条 2026-12-08 11:00"
        + _cfm_table_rows(
            [
                ["DDR5 RDIMM 32GB", "$1100.00", "$70.00", "6.80%", "$1030.00", "$1500.00", "$1000.00"],
            ]
        )
        + 'var data = [{"date":"12-15","index":2458.57},{"date":"12-16","index":2460.00}];'
        + 'var data1 = [{"date":"12-31","index":3945.39},{"date":"01-02","index":4447.74}];'
    )
    parsed = svc.parse_cfm_price(html, anchor=date(2026, 12, 17))
    tables = {table["id"]: table for table in parsed["tables"]}
    assert set(tables) == {"wafer_spot", "dram_chip", "server_rdimm"}
    assert tables["wafer_spot"]["as_of"] == "2026-12-16 18:00"
    assert tables["wafer_spot"]["rows"][0]["name"] == "1Tb TLC"
    assert tables["wafer_spot"]["rows"][1]["price"] == 14.0
    assert tables["dram_chip"]["rows"][0]["high"] == 48.0
    assert tables["server_rdimm"]["rows"][0]["change_pct"] == 6.8
    # var data = NAND 指数；var data1 = DRAM 指数（含跨年补年份）
    assert parsed["indices"]["nand"][-1] == {"date": "2026-12-16", "value": 2460.0}
    assert parsed["indices"]["dram"] == [
        {"date": "2025-12-31", "value": 3945.39},
        {"date": "2026-01-02", "value": 4447.74},
    ]


def test_解析CFM单品历史主报价序列():
    weekly = (
        'var sampleData = ['
        '{"date":"12/08","value":"46","category":"本周价($)"},'
        '{"date":"12/08","value":"48","category":"周高点($)"},'
        '{"date":"12/15","value":"46","category":"本周价($)"},'
        '{"date":"12/15","value":"44","category":"周低点($)"}'
        "];"
    )
    rows = svc.parse_cfm_item_history(weekly, anchor=date(2026, 12, 17))
    assert rows == [
        {"date": "2026-12-08", "value": 46.0},
        {"date": "2026-12-15", "value": 46.0},
    ]

    monthly = (
        'var sampleData = ['
        '{"date":"2026-11-06","value":"1030","category":"本月价($)"},'
        '{"date":"2026-12-08","value":"1100","category":"本月价($)"}'
        "];"
    )
    monthly_rows = svc.parse_cfm_item_history(monthly)
    assert monthly_rows[-1] == {"date": "2026-12-08", "value": 1100.0}


def test_解析CFM单品历史缺失或空串():
    assert svc.parse_cfm_item_history("") == []
    assert svc.parse_cfm_item_history('<script>var sampleData = [];</script>') == []


def test_解析TrendForce现货表():
    dram_html = (
        "<table><tr><th>项目</th><th>日高点</th><th>日低点</th><th>盘高点</th>"
        "<th>盘低点</th><th>盘平均</th><th>盘涨跌幅</th></tr>"
        "<tr><td>DDR5 16Gb (2Gx8) 4800/5600</td><td>53</td><td>52</td><td>53</td>"
        "<td>52</td><td>52.50</td><td>&#9660; -1.32 %</td></tr>"
        "<tr><td>DDR5 16Gb (2Gx8) eTT</td><td>31</td><td>30</td><td>31</td>"
        "<td>30</td><td>30.50</td><td>-0.33%</td></tr>"
        "<tr><td>DDR4 16Gb (2Gx8) 3200</td><td>69</td><td>68</td><td>69</td>"
        "<td>68</td><td>68.50</td><td>-0.73%</td></tr>"
        "<tr><td>DDR4 8Gb (1Gx8) 3200</td><td>40</td><td>39</td><td>40</td>"
        "<td>39</td><td>39.80</td><td>-0.85%</td></tr></table>"
    )
    rows = svc.parse_trendforce_dram_spot(dram_html)
    assert [row["name"] for row in rows] == [
        "DDR5 16Gb (2Gx8) 4800/5600",
        "DDR4 16Gb (2Gx8) 3200",
        "DDR4 8Gb (1Gx8) 3200",
    ]
    assert rows[0]["avg"] == 52.5
    assert rows[0]["change_pct"] == -1.32

    empty_prefix = "<table><tr><td>ignore</td></tr></table>"
    wafer_html = (
        empty_prefix
        + empty_prefix
        + "<table><tr><td>项目</td><td>周高点</td><td>周低点</td><td>盘高点</td>"
        "<td>盘低点</td><td>盘平均</td><td>盘涨跌幅</td></tr>"
        "<tr><td>512Gb TLC</td><td>13</td><td>10</td><td>13</td><td>10</td>"
        "<td>10.069</td><td>-20.46%</td></tr>"
        "<tr><td>256Gb TLC</td><td>15</td><td>12</td><td>15</td><td>12</td>"
        "<td>12.696</td><td>-23.73%</td></tr></table>"
    )
    wafer_rows = svc.parse_trendforce_wafer_spot(wafer_html)
    assert [row["name"] for row in wafer_rows] == ["512Gb TLC", "256Gb TLC"]
    assert wafer_rows[0]["avg"] == 10.069


def test_解析RunPod定价JSONLD():
    graph = {
        "@graph": [
            {
                "@type": "Product",
                "name": "H100 SXM GPU on Runpod",
                "offers": {"@type": "Offer", "price": "4.39", "priceCurrency": "USD"},
            },
            {
                "@type": "Product",
                "name": "RTX 4090 GPU on Runpod",
                "offers": {"@type": "Offer", "price": 0.89, "priceCurrency": "USD"},
            },
            {
                "@type": "Product",
                "name": "Pro 6000 MIG 48GB GPU on Runpod",
                "offers": {"@type": "Offer", "price": "1.39"},
            },
            {"@type": "Organization", "name": "Runpod"},
        ]
    }
    html = (
        '<script type="application/ld+json">'
        + json.dumps(graph)
        + "</script>"
    )
    rows = svc.parse_runpod_pricing(html)
    assert rows == [
        {"model": "H100 SXM", "price": 4.39, "currency": "USD"},
        {"model": "RTX 4090", "price": 0.89, "currency": "USD"},
    ]


def test_解析Lambda定价表并排除GH200():
    html = (
        "<table><tr><th>Plan</th><th>VRAM/GPU</th><th>vCPUs</th><th>RAM</th>"
        "<th>STORAGE</th><th>PRICE/GPU/HR*</th></tr>"
        "<tr><td>NVIDIA B200 SXM6 180 GB</td><td>180 GB</td><td>28</td><td>220 GB</td><td>SSD</td><td>$7.99</td></tr>"
        "<tr><td>NVIDIA GH200 96 GB</td><td>96 GB</td><td>20</td><td>120 GB</td><td>SSD</td><td>$2.59</td></tr>"
        "<tr><td>NVIDIA H100 SXM 80 GB</td><td>80 GB</td><td>26</td><td>200 GB</td><td>SSD</td><td>$4.89</td></tr>"
        "</table>"
    )
    rows = svc.parse_lambda_pricing(html)
    assert [(row["model"], row["price"]) for row in rows] == [
        ("B200 SXM6 180 GB", 7.99),
        ("H100 SXM 80 GB", 4.89),
    ]


def test_解析优云智算价格表按卡折算并兼容斜杠():
    html = """
    <div class="pl-table-card" id="rtx4090">
      <div class="pl-table-name">RTX4090</div>
      <div class="pl-table-spec">24G</div>
      <table>
        <tr><th>GPU</th><th>CPU&amp;内存</th><th>按量计费</th><th>包日</th><th>包月</th><th>抢占式</th></tr>
        <tr><td>1*GPU</td><td>14C 32G</td><td class="pl-price">1.92</td><td class="pl-price">42.33</td><td class="pl-price">1154.64</td><td class="pl-price">1.31</td></tr>
        <tr><td>4*GPU</td><td>56C 128G</td><td class="pl-price">7.68</td><td class="pl-price">169.32</td><td class="pl-price">4618.56</td><td class="pl-price">5.24</td></tr>
      </table>
    </div>
    <div class="pl-table-card" id="h20">
      <div class="pl-table-name">H20</div>
      <div class="pl-table-spec">96G</div>
      <table>
        <tr><th>GPU</th><th>CPU&amp;内存</th><th>按量计费</th><th>包日</th><th>包月</th><th>抢占式</th></tr>
        <tr><td>1*GPU</td><td>16C 64G</td><td class="pl-price">7.50</td><td class="pl-price">165.00</td><td class="pl-price">4500.00</td><td class="pl-price">/</td></tr>
      </table>
    </div>
    <div class="pl-table-card" id="rtx2080ti">
      <div class="pl-table-name">RTX2080Ti</div>
      <div class="pl-table-spec">11G</div>
      <table>
        <tr><th>GPU</th><th>CPU&amp;内存</th><th>按量计费</th><th>包日</th><th>包月</th><th>抢占式</th></tr>
        <tr><td>4*GPU</td><td>16C 96G</td><td class="pl-price">1.86</td><td class="pl-price">41.00</td><td class="pl-price">1118.40</td><td class="pl-price">1.40</td></tr>
      </table>
    </div>
    """
    rows = {row["id"]: row for row in svc.parse_compshare_pricing(html)}
    assert rows["rtx4090"]["on_demand"] == 1.92
    assert rows["rtx4090"]["preemptible"] == 1.31
    assert rows["rtx4090"]["preemptible_discount_pct"] == 31.77
    assert rows["h20"]["on_demand"] == 7.5
    assert rows["h20"]["preemptible"] is None
    assert rows["h20"]["preemptible_discount_pct"] is None
    assert rows["rtx2080ti"]["on_demand"] == 0.465
    assert rows["rtx2080ti"]["preemptible"] == 0.35


def test_解析汇率与A股需求代理():
    assert svc._parse_fx_quote('v_whUSDCNY="310~美元人民币~USDCNY~6.7108~0~20261217";') == 6.7108
    assert svc._parse_fx_quote("garbage") is None

    def bars(values: list[float]):
        return [SimpleNamespace(close=value) for value in values]

    index_bars = bars([100.0] * 20 + [100.0])
    stock_bars = {
        "sz000977": bars([100.0] * 20 + [110.0]),
        "sh603019": bars([100.0] * 20 + [105.0]),
        "sh688256": bars([100.0] * 10),
    }
    parsed = svc.parse_demand_proxy(index_bars, stock_bars)
    assert parsed["index"]["change_20d_pct"] == 0.0
    assert parsed["avg_relative_20d_pct"] == 7.5
    assert len(parsed["rows"]) == 2


def _domestic_row(card_id: str, on_demand: float, discount: float | None) -> dict:
    return {
        "id": card_id,
        "model": card_id,
        "on_demand": on_demand,
        "preemptible_discount_pct": discount,
    }


def test_合成紧张度缺失分项重新归一化权重():
    domestic = [
        _domestic_row("rtx4090", 1.92, 31.77),
        _domestic_row("rtx5090", 3.36, 37.5),
        _domestic_row("h20", 7.5, None),
    ]
    overseas = [{"model": "RTX 4090", "price": 0.89}]
    demand = {"avg_relative_20d_pct": 2.0, "rows": [], "index": {}}
    result = svc.build_tightness(
        domestic_rows=domestic,
        overseas_runpod=overseas,
        gpu_history=[],
        current_day="2026-12-17",
        demand=demand,
        fx_rate=6.7,
    )
    subs = {item["id"]: item for item in result["subscores"]}
    assert subs["rent_momentum"]["available"] is False
    assert subs["inventory"]["available"] is False
    assert subs["inventory"]["reason"] == "public_unavailable"
    # 可用权重 = 25 + 15 + 15 = 55
    assert result["available_weight"] == 55
    assert result["confidence"] == 55.0
    assert result["total_weight"] == 100
    # 供给折扣中位数 34.635 -> (50-34.635)/50*100
    assert subs["supply_discount"]["value"] == 34.63
    assert subs["supply_discount"]["score"] == round((50 - 34.635) / 50 * 100, 1)
    # 国内 1.92/6.7=0.2866 USD vs 海外 0.89 -> ratio 0.322
    assert subs["domestic_spread"]["value"] == 0.322
    assert subs["domestic_spread"]["score"] == round((0.322 - 0.3) / 0.7 * 100, 1)
    # 需求代理 50 + 2*2.5 = 55
    assert subs["demand_proxy"]["score"] == 55.0
    expected = (
        subs["supply_discount"]["score"] * 25
        + subs["domestic_spread"]["score"] * 15
        + subs["demand_proxy"]["score"] * 15
    ) / 55
    assert result["score"] == round(expected, 1)
    assert result["level"] == "loose"


def test_合成紧张度租价动量与档位():
    history = [
        (
            "2026-12-01",
            {
                "compshare": {
                    "rtx4090": {"on_demand": 2.0},
                    "rtx5090": {"on_demand": 4.0},
                }
            },
        )
    ]
    domestic = [
        _domestic_row("rtx4090", 2.2, 30.0),
        _domestic_row("rtx5090", 4.4, 30.0),
    ]
    result = svc.build_tightness(
        domestic_rows=domestic,
        overseas_runpod=[],
        gpu_history=history,
        current_day="2026-12-10",
        demand=None,
        fx_rate=None,
    )
    subs = {item["id"]: item for item in result["subscores"]}
    assert subs["rent_momentum"]["available"] is True
    assert subs["rent_momentum"]["value"] == 10.0
    assert subs["rent_momentum"]["window_days"] == 7
    assert subs["rent_momentum"]["sample_count"] == 2
    assert subs["rent_momentum"]["score"] == 75.0
    # supply discount 30 -> 40；两者加权 (75*35+40*25)/60
    assert result["available_weight"] == 60
    expected = (75.0 * 35 + 40.0 * 25) / 60
    assert result["score"] == round(expected, 1)
    assert result["level"] == "balanced"


def test_价格变化按日快照窗口计算():
    history = [
        ("2026-12-05", 4.2),
        ("2026-12-10", 4.4),
    ]
    # 最新 12-10，7 日前为 12-03：历史里没有 <=12-03 的点
    assert svc._change_pct_from_history(history, 7) is None
    history.insert(0, ("2026-12-01", 4.0))
    assert svc._change_pct_from_history(history, 7) == 10.0
    assert svc._change_pct_from_history(history[:1], 7) is None


def test_目录包含内存与算力页签():
    from src.modules.market import etf_share_service

    payload = etf_share_service.catalog_payload()
    groups = {group["id"]: group for group in payload["groups"]}
    assert "memoryCompute" in groups
    assert groups["memoryCompute"]["available"] is True
    assert groups["memoryCompute"]["category"] == "market"
    assert groups["memoryCompute"]["funds"] == []
