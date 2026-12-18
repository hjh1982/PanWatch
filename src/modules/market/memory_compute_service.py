"""内存与算力价格跟踪：全球存储价格、英伟达云租金与中国算力紧张度代理。

数据口径（均为公开网页/接口的可得数据，页面需明确标注）：
- 全球内存：CFM 闪存市场报价中心（Flash Wafer 现货日度、DDR 颗粒周度、
  服务器 RDIMM 月度公开价、DRAM/NAND 周度指数、重点单品历史）；TrendForce
  现货表作为独立价格源交叉验证。TrendForce 合约价为付费内容，公开页无数值。
- 英伟达算力价格：RunPod 与 Lambda 公开按需标价（USD/GPU/时）。Vast.ai 竞价
  接口在当前环境不可达，页面标注为回退口径；本页按日写入快照以累计 7/30 日
  变化。
- 中国算力现货紧张程度：0–100 合成指数（分项权重：租价动量 35%、抢占折扣
  25%、国内外价差 15%、A 股算力链相对强度 15%、库存 10%）。公开数据没有
  真实售罄/库存接口，缺失分项不参与加权，置信度 = 可用分项权重占比。
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import math
import re
import statistics
import threading
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from marketdata.vendors.kline import fetch_tencent_kline_raw

from src.modules.market.etf_share_service import _require_group, today_cn
from src.modules.market.statistics_store import StatisticsStore
from src.platform.marketdata.collectors.market_http import market_get
from src.platform.persistence.models import MemoryComputeSnapshot

logger = logging.getLogger(__name__)

MEMORY_COMPUTE_GROUP_ID = "memoryCompute"

_CN_TZ = ZoneInfo("Asia/Shanghai")
_CACHE_TTL_S = 6 * 3600
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_HEADERS_CN = {"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9"}
_HEADERS_EN = {"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9"}

_CFM_URL = "https://www.chinaflashmarket.com/price"
_CFM_HOST = "www.chinaflashmarket.com"
_CFM_ITEM_DEFS: tuple[dict[str, str], ...] = (
    {
        "id": "cfm_ddr5_16gb",
        "name": "DDR5 16Gb Major",
        "path": "/price/ews/100266",
        "cadence": "weekly",
    },
    {
        "id": "cfm_ddr4_16gb",
        "name": "DDR4 16Gb 3200",
        "path": "/price/ews/100222",
        "cadence": "weekly",
    },
    {
        "id": "cfm_ddr4_8gb",
        "name": "DDR4 8Gb 3200",
        "path": "/price/ews/100221",
        "cadence": "weekly",
    },
    {
        "id": "cfm_nand_1tb",
        "name": "1Tb TLC",
        "path": "/price/in/100242",
        "cadence": "daily",
    },
    {
        "id": "cfm_nand_512gb",
        "name": "512Gb TLC",
        "path": "/price/in/100170",
        "cadence": "daily",
    },
    {
        "id": "cfm_rdimm_ddr5_32g",
        "name": "DDR5 RDIMM 32GB",
        "path": "/price/ems/100262",
        "cadence": "monthly",
    },
    {
        "id": "cfm_rdimm_ddr4_16g",
        "name": "DDR4 RDIMM 16GB 3200",
        "path": "/price/ems/100254",
        "cadence": "monthly",
    },
)
_CFM_TABLES: tuple[tuple[str, int], ...] = (
    ("wafer_spot", 0),
    ("dram_chip", 1),
    ("server_rdimm", 2),
)

_TRENDFORCE_DRAM_URL = "https://www.trendforce.cn/price/dram/dram_spot"
_TRENDFORCE_FLASH_URL = "https://www.trendforce.cn/price/flash/flash_spot"
_TRENDFORCE_HOST = "www.trendforce.cn"

_RUNPOD_URL = "https://www.runpod.io/pricing"
_RUNPOD_HOST = "www.runpod.io"
_LAMBDA_URL = "https://lambda.com/pricing"
_LAMBDA_HOST = "lambda.com"
_COMPSHARE_URL = "https://www.compshare.cn/price-list"
_COMPSHARE_HOST = "www.compshare.cn"

_QUOTE_URL = "https://qt.gtimg.cn/q="
_QUOTE_HEADERS = {"Referer": "https://gu.qq.com/"}
_FX_SYMBOL = "whUSDCNY"

_DEMAND_INDEX_SYMBOL = "sh000300"
_DEMAND_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("sz000977", "浪潮信息"),
    ("sh603019", "中科曙光"),
    ("sh688256", "寒武纪"),
    ("sh601138", "工业富联"),
)
_DEMAND_LOOKBACK = 20

_GPU_OVERSEAS_MODELS = (
    "B300",
    "B200",
    "H200",
    "H100 SXM",
    "H100 PCIe",
    "H100 NVL",
    "A100 SXM",
    "A100 PCIe",
    "L40S",
    "L40",
    "A40",
    "RTX A6000",
    "RTX 5090",
    "RTX 4090",
)
_RENT_MOMENTUM_MODELS = ("rtx4090", "rtx5090", "h20", "a800", "a100")

_TIGHTNESS_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("rent_momentum", 35),
    ("supply_discount", 25),
    ("domestic_spread", 15),
    ("demand_proxy", 15),
    ("inventory", 10),
)
_TIGHTNESS_TOTAL_WEIGHT = sum(weight for _, weight in _TIGHTNESS_WEIGHTS)

_store = StatisticsStore(
    namespace=MEMORY_COMPUTE_GROUP_ID, default_ttl_sec=_CACHE_TTL_S
)
_lock = threading.Lock()


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip()
    if not text or text in ("-", "—", "–", "/"):
        return None
    text = text.replace(",", "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        number = float(match.group(0))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _clean_cell(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html_lib.unescape(text).replace("\xa0", " ")
    return " ".join(text.split())


def _table_blocks(html: str) -> list[dict[str, Any]]:
    """提取全部表格行及每张表之前最近的日期时间标注。"""
    if not isinstance(html, str):
        return []
    blocks: list[dict[str, Any]] = []
    previous_end = 0
    for match in re.finditer(r"<table[\s\S]*?</table>", html, re.I):
        segment = html[previous_end : match.start()]
        stamps = re.findall(
            r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?", segment
        )
        rows: list[list[str]] = []
        for row in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", match.group(0), re.I):
            cells = [
                _clean_cell(cell)
                for cell in re.findall(
                    r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", row, re.I
                )
            ]
            if cells:
                rows.append(cells)
        blocks.append({"as_of": stamps[-1] if stamps else None, "rows": rows})
        previous_end = match.end()
    return blocks


def _infer_past_date(month: int, day: int, anchor: date) -> date:
    candidate = date(anchor.year, month, day)
    if candidate > anchor + timedelta(days=7):
        candidate = date(anchor.year - 1, month, day)
    return candidate


def _infer_month_day_points(
    points: list[tuple[str, float]], anchor: date
) -> list[dict[str, Any]]:
    """把 MM-DD 序列按时间倒推补全年份，返回升序 ISO 日期。"""
    out: list[tuple[date, float]] = []
    next_day: date | None = None
    for raw, value in reversed(points):
        parts = str(raw).strip().split("-")
        if len(parts) != 2:
            continue
        try:
            month, day = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if next_day is None:
            current = _infer_past_date(month, day, anchor)
        else:
            candidate = date(next_day.year, month, day)
            if candidate > next_day:
                candidate = date(next_day.year - 1, month, day)
            current = candidate
        out.append((current, float(value)))
        next_day = current
    out.sort(key=lambda item: item[0])
    return [{"date": day.isoformat(), "value": value} for day, value in out]


def _parse_index_points(
    html: str, marker: str, anchor: date
) -> list[dict[str, Any]]:
    match = re.search(
        rf"{marker}\s*=\s*(\[[\s\S]*?\])\s*;", html
    )
    if not match:
        return []
    try:
        raw = json.loads(match.group(1))
    except (TypeError, ValueError):
        return []
    points: list[tuple[str, float]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        day = str(item.get("date") or "").strip()
        value = _to_float(item.get("index"))
        if day and value is not None:
            points.append((day, value))
    return _infer_month_day_points(points, anchor)


def parse_cfm_price(
    html: Any, anchor: date | None = None
) -> dict[str, Any]:
    """解析 CFM 报价中心主页：前三张表 + DRAM/NAND 周度指数。"""
    if not isinstance(html, str):
        return {"tables": [], "indices": {}}
    anchor_day = anchor or today_cn()
    blocks = _table_blocks(html)
    tables: list[dict[str, Any]] = []
    for table_id, index in _CFM_TABLES:
        if index >= len(blocks):
            continue
        block = blocks[index]
        rows: list[dict[str, Any]] = []
        for cells in block["rows"]:
            if len(cells) < 7 or cells[0] in ("产品", "项目"):
                continue
            name = cells[0].strip()
            price = _to_float(cells[1])
            if not name or price is None:
                continue
            rows.append(
                {
                    "name": name,
                    "price": price,
                    "change": _to_float(cells[2]),
                    "change_pct": _to_float(cells[3]),
                    "prev": _to_float(cells[4]),
                    "high": _to_float(cells[5]),
                    "low": _to_float(cells[6]),
                }
            )
        if rows:
            tables.append(
                {"id": table_id, "as_of": block.get("as_of"), "rows": rows}
            )
    indices: dict[str, list[dict[str, Any]]] = {}
    nand = _parse_index_points(html, r"var\s+data", anchor_day)
    dram = _parse_index_points(html, r"var\s+data1", anchor_day)
    if nand:
        indices["nand"] = nand
    if dram:
        indices["dram"] = dram
    return {"tables": tables, "indices": indices}


def parse_cfm_item_history(
    html: Any, anchor: date | None = None
) -> list[dict[str, Any]]:
    """解析 CFM 单品页 sampleData 中的主报价序列（周/月/日）。"""
    if not isinstance(html, str):
        return []
    match = re.search(r"var\s+sampleData\s*=\s*(\[[\s\S]*?\])\s*;", html)
    if not match:
        return []
    try:
        raw = json.loads(match.group(1))
    except (TypeError, ValueError):
        return []
    anchor_day = anchor or today_cn()
    categories = {
        str(item.get("category") or "")
        for item in raw
        if isinstance(item, dict)
    }
    main_category = next(
        (
            name
            for name in ("本周价($)", "本月价($)", "收盘价($)")
            if name in categories
        ),
        None,
    )
    if main_category is None:
        return []
    points: dict[str, float] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        if str(item.get("category") or "") != main_category:
            continue
        raw_day = str(item.get("date") or "").strip()
        value = _to_float(item.get("value"))
        if not raw_day or value is None:
            continue
        if "-" in raw_day:
            parts = raw_day.split("-")
            if len(parts) != 3:
                continue
            try:
                iso = date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
            except ValueError:
                continue
        else:
            parts = raw_day.split("/")
            if len(parts) != 2:
                continue
            try:
                inferred = _infer_past_date(int(parts[0]), int(parts[1]), anchor_day)
            except ValueError:
                continue
            iso = inferred.isoformat()
        points[iso] = value
    return [
        {"date": day, "value": points[day]}
        for day in sorted(points)
    ]


def _parse_trendforce_table(
    html: Any, table_index: int, name_filters: tuple[str, ...], exclude: tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    if not isinstance(html, str):
        return []
    blocks = _table_blocks(html)
    if table_index >= len(blocks):
        return []
    rows: list[dict[str, Any]] = []
    for cells in blocks[table_index]["rows"]:
        if len(cells) < 7 or cells[0] in ("项目", "品牌"):
            continue
        name = cells[0].strip()
        if name_filters and not any(token in name for token in name_filters):
            continue
        if any(token in name for token in exclude):
            continue
        avg = _to_float(cells[5])
        if avg is None:
            continue
        rows.append(
            {
                "name": name,
                "avg": avg,
                "change_pct": _to_float(cells[6]),
                "high": _to_float(cells[1]),
                "low": _to_float(cells[2]),
            }
        )
    return rows


def parse_trendforce_dram_spot(html: Any) -> list[dict[str, Any]]:
    return _parse_trendforce_table(
        html,
        0,
        ("DDR5 16Gb", "DDR4 16Gb", "DDR4 8Gb"),
        exclude=("eTT",),
    )


def parse_trendforce_wafer_spot(html: Any) -> list[dict[str, Any]]:
    return _parse_trendforce_table(html, 2, ("512Gb TLC", "256Gb TLC"))


def _normalize_runpod_model(name: str) -> str:
    return re.sub(r"\s+GPU on Runpod\s*$", "", name or "").strip()


def parse_runpod_pricing(html: Any) -> list[dict[str, Any]]:
    """从 RunPod 定价页 JSON-LD Product 列表提取 GPU 按需标价。"""
    if not isinstance(html, str):
        return []
    out: list[dict[str, Any]] = []
    for block in re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>([\s\S]*?)</script>',
        html,
        re.I,
    ):
        try:
            data = json.loads(block)
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        if not isinstance(graph, list):
            continue
        for item in graph:
            if not isinstance(item, dict) or item.get("@type") != "Product":
                continue
            offers = item.get("offers")
            if not isinstance(offers, dict):
                continue
            price = _to_float(offers.get("price"))
            model = _normalize_runpod_model(str(item.get("name") or ""))
            if price is None or price <= 0 or not model:
                continue
            if not any(token in model for token in _GPU_OVERSEAS_MODELS):
                continue
            out.append(
                {
                    "model": model,
                    "price": price,
                    "currency": str(offers.get("priceCurrency") or "USD"),
                }
            )
    order = {name: index for index, name in enumerate(_GPU_OVERSEAS_MODELS)}
    out.sort(key=lambda item: (order.get(item["model"], 999), item["model"]))
    return out


def parse_lambda_pricing(html: Any) -> list[dict[str, Any]]:
    """解析 Lambda 定价页 1x 实例表（最后一张含 VRAM/GPU 与 PRICE/GPU/HR 的表）。"""
    if not isinstance(html, str):
        return []
    target_rows: list[list[str]] | None = None
    for table in re.findall(r"<table[\s\S]*?</table>", html, re.I):
        rows: list[list[str]] = []
        for row in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", table, re.I):
            cells = [
                _clean_cell(cell)
                for cell in re.findall(
                    r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", row, re.I
                )
            ]
            if cells:
                rows.append(cells)
        if not rows:
            continue
        header = " ".join(rows[0])
        if "VRAM/GPU" in header and "PRICE/GPU/HR" in header:
            target_rows = rows
    if not target_rows:
        return []
    out: list[dict[str, Any]] = []
    for cells in target_rows[1:]:
        if not cells:
            continue
        name = cells[0].strip()
        price = _to_float(cells[-1])
        if not name or price is None or price <= 0:
            continue
        model = re.sub(r"^NVIDIA\s+", "", name).strip()
        if "GH200" in model or not any(
            token in model for token in _GPU_OVERSEAS_MODELS
        ):
            continue
        vram = cells[1] if len(cells) > 1 else None
        out.append({"model": model, "price": price, "currency": "USD", "vram": vram})
    return out


def parse_compshare_pricing(html: Any) -> list[dict[str, Any]]:
    """解析优云智算价格列表：每个 GPU 卡片取单卡最低按量价并按卡折算。"""
    if not isinstance(html, str):
        return []
    out: list[dict[str, Any]] = []
    for match in re.finditer(
        r'<div class="pl-table-card" id="([^"]+)">([\s\S]*?)</table>', html
    ):
        card_id, body = match.group(1).strip(), match.group(2)
        name_match = re.search(r'class="pl-table-name">([^<]+)<', body)
        spec_match = re.search(r'class="pl-table-spec">([^<]+)<', body)
        name = html_lib.unescape(name_match.group(1)).strip() if name_match else card_id
        spec = html_lib.unescape(spec_match.group(1)).strip() if spec_match else ""
        rows: list[dict[str, Any]] = []
        for row_html in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", body, re.I):
            cells = [
                _clean_cell(cell)
                for cell in re.findall(
                    r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", row_html, re.I
                )
            ]
            if len(cells) < 6:
                continue
            gpu_match = re.match(r"^(\d+)\s*\*\s*GPU$", cells[0].strip(), re.I)
            if not gpu_match:
                continue
            count = int(gpu_match.group(1))
            on_demand = _to_float(cells[2])
            if not count or on_demand is None:
                continue
            daily = _to_float(cells[3])
            monthly = _to_float(cells[4])
            preemptible = _to_float(cells[5])
            rows.append(
                {
                    "gpu_count": count,
                    "cpu_mem": cells[1],
                    "on_demand": on_demand / count,
                    "daily": daily / count if daily is not None else None,
                    "monthly": monthly / count if monthly is not None else None,
                    "preemptible": preemptible / count
                    if preemptible is not None
                    else None,
                }
            )
        if not rows:
            continue
        best = min(rows, key=lambda item: item["on_demand"])
        discount = None
        if best["preemptible"] is not None and best["on_demand"] > 0:
            discount = round((1 - best["preemptible"] / best["on_demand"]) * 100, 2)
        out.append(
            {
                "id": card_id,
                "model": name,
                "spec": spec,
                "gpu_count": best["gpu_count"],
                "cpu_mem": best["cpu_mem"],
                "on_demand": round(best["on_demand"], 4),
                "daily": round(best["daily"], 2) if best["daily"] else None,
                "monthly": round(best["monthly"], 2) if best["monthly"] else None,
                "preemptible": round(best["preemptible"], 4)
                if best["preemptible"] is not None
                else None,
                "preemptible_discount_pct": discount,
            }
        )
    return out


def _parse_fx_quote(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    for part in text.split(";"):
        head, _, value = part.strip().partition("=")
        if not head.startswith("v_"):
            continue
        fields = value.strip().strip('"').split("~")
        if len(fields) < 4:
            continue
        rate = _to_float(fields[3])
        if rate is not None and 1 < rate < 20:
            return rate
    return None


def _bars_return(bars: list[Any], lookback: int) -> float | None:
    closes = [float(bar.close) for bar in bars if float(getattr(bar, "close", 0) or 0) > 0]
    if len(closes) < lookback + 1:
        return None
    base = closes[-lookback - 1]
    if base <= 0:
        return None
    return (closes[-1] / base - 1) * 100


def parse_demand_proxy(
    index_bars: list[Any], stock_bars: dict[str, list[Any]]
) -> dict[str, Any]:
    """A 股算力链 20 日相对沪深 300 强度（纯计算，便于测试）。"""
    index_return = _bars_return(index_bars, _DEMAND_LOOKBACK)
    rows: list[dict[str, Any]] = []
    for symbol, name in _DEMAND_SYMBOLS:
        change = _bars_return(stock_bars.get(symbol, []), _DEMAND_LOOKBACK)
        if change is None:
            continue
        relative = change - index_return if index_return is not None else None
        rows.append(
            {
                "symbol": symbol,
                "name": name,
                "change_20d_pct": round(change, 2),
                "relative_20d_pct": round(relative, 2)
                if relative is not None
                else None,
            }
        )
    relatives = [
        row["relative_20d_pct"]
        for row in rows
        if isinstance(row.get("relative_20d_pct"), (int, float))
    ]
    avg_relative = round(statistics.fmean(relatives), 2) if relatives else None
    return {
        "index": {
            "symbol": _DEMAND_INDEX_SYMBOL,
            "change_20d_pct": round(index_return, 2)
            if index_return is not None
            else None,
        },
        "rows": rows,
        "avg_relative_20d_pct": avg_relative,
    }


def _fetch_cfm_home() -> dict[str, Any]:
    text = market_get(
        _CFM_URL,
        host_key=_CFM_HOST,
        headers=_HEADERS_CN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="CFM内存报价",
    )
    parsed = parse_cfm_price(text)
    if not parsed.get("tables") and not parsed.get("indices"):
        raise ValueError("CFM 报价解析为空")
    return parsed


def _fetch_cfm_items() -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for item in _CFM_ITEM_DEFS:
        text = market_get(
            f"https://{_CFM_HOST}{item['path']}",
            host_key=_CFM_HOST,
            headers=_HEADERS_CN,
            parse="text",
            timeout=15.0,
            total_timeout=30.0,
            retries=1,
            min_interval_s=0.4,
            log_label=f"CFM单品-{item['name']}",
        )
        rows = parse_cfm_item_history(text)
        if rows:
            out[item["id"]] = rows
    return out


def _fetch_trendforce_dram() -> list[dict[str, Any]]:
    text = market_get(
        _TRENDFORCE_DRAM_URL,
        host_key=_TRENDFORCE_HOST,
        headers=_HEADERS_CN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="TrendForce DRAM现货",
    )
    rows = parse_trendforce_dram_spot(text)
    if not rows:
        raise ValueError("TrendForce DRAM 现货解析为空")
    return rows


def _fetch_trendforce_wafer() -> list[dict[str, Any]]:
    text = market_get(
        _TRENDFORCE_FLASH_URL,
        host_key=_TRENDFORCE_HOST,
        headers=_HEADERS_CN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="TrendForce NAND现货",
    )
    rows = parse_trendforce_wafer_spot(text)
    if not rows:
        raise ValueError("TrendForce NAND 现货解析为空")
    return rows


def _fetch_runpod() -> list[dict[str, Any]]:
    text = market_get(
        _RUNPOD_URL,
        host_key=_RUNPOD_HOST,
        headers=_HEADERS_EN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="RunPod GPU定价",
    )
    rows = parse_runpod_pricing(text)
    if not rows:
        raise ValueError("RunPod 定价解析为空")
    return rows


def _fetch_lambda() -> list[dict[str, Any]]:
    text = market_get(
        _LAMBDA_URL,
        host_key=_LAMBDA_HOST,
        headers=_HEADERS_EN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="Lambda GPU定价",
    )
    rows = parse_lambda_pricing(text)
    if not rows:
        raise ValueError("Lambda 定价解析为空")
    return rows


def _fetch_compshare() -> list[dict[str, Any]]:
    text = market_get(
        _COMPSHARE_URL,
        host_key=_COMPSHARE_HOST,
        headers=_HEADERS_CN,
        parse="text",
        timeout=20.0,
        total_timeout=40.0,
        log_label="优云智算GPU定价",
    )
    rows = parse_compshare_pricing(text)
    if not rows:
        raise ValueError("优云智算定价解析为空")
    return rows


def _fetch_fx() -> dict[str, Any]:
    text = market_get(
        f"{_QUOTE_URL}{_FX_SYMBOL}",
        host_key="qt.gtimg.cn",
        headers=_QUOTE_HEADERS,
        parse="text",
        encoding="gbk",
        timeout=10.0,
        total_timeout=20.0,
        force_ipv4=True,
        log_label="美元人民币汇率",
    )
    rate = _parse_fx_quote(text)
    if rate is None:
        raise ValueError("USD/CNY 汇率解析为空")
    return {"symbol": _FX_SYMBOL, "rate": rate}


def _fetch_demand() -> dict[str, Any]:
    index_bars = fetch_tencent_kline_raw(_DEMAND_INDEX_SYMBOL, 40)
    stock_bars: dict[str, list[Any]] = {}
    for symbol, _ in _DEMAND_SYMBOLS:
        try:
            stock_bars[symbol] = fetch_tencent_kline_raw(symbol, 40)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[内存与算力] 算力链行情 %s 获取失败: %s", symbol, exc)
    parsed = parse_demand_proxy(index_bars, stock_bars)
    if parsed.get("avg_relative_20d_pct") is None:
        raise ValueError("A股算力链行情为空")
    return parsed


def _fetch_memory_stock() -> dict[str, Any]:
    from src.modules.market.us_compare_service import _fetch_nasdaq

    points = _fetch_nasdaq("MU", today_cn() - timedelta(days=120))
    closes = [point.close for point in points if point.close and point.close > 0]
    if len(closes) < _DEMAND_LOOKBACK + 1:
        raise ValueError("MU 历史行情不足")
    base = closes[-_DEMAND_LOOKBACK - 1]
    return {
        "symbol": "MU",
        "latest_date": points[-1].date,
        "change_20d_pct": round((closes[-1] / base - 1) * 100, 2),
    }


def _load_cached(
    key: str, fetcher: Callable[[], Any], *, force: bool
) -> tuple[Any | None, str]:
    if not force:
        cached = _store.get(key)
        if cached is not None:
            return cached, "cached"
    previous = _store.get(key, allow_stale=True)
    try:
        fresh = fetcher()
    except Exception as exc:  # noqa: BLE001
        logger.warning("[内存与算力] %s 刷新失败: %s", key, exc)
        fresh = None
    if fresh:
        _store.set(key, fresh)
        return fresh, "fresh"
    if previous is not None:
        return previous, "stale"
    return None, "missing"


def _upsert_snapshot(
    db: Session, trade_date: str, source: str, payload: dict[str, Any]
) -> None:
    row = (
        db.query(MemoryComputeSnapshot)
        .filter(
            MemoryComputeSnapshot.trade_date == trade_date,
            MemoryComputeSnapshot.source == source,
        )
        .first()
    )
    if row is None:
        db.add(
            MemoryComputeSnapshot(
                trade_date=trade_date,
                source=source,
                payload=payload,
            )
        )
    else:
        row.payload = payload
        row.fetched_at = datetime.now(_CN_TZ).replace(tzinfo=None)
    db.commit()


def _load_snapshot_history(
    db: Session, source: str, days_back: int = 60
) -> list[tuple[str, dict[str, Any]]]:
    start = (today_cn() - timedelta(days=days_back)).isoformat()
    rows = (
        db.query(MemoryComputeSnapshot)
        .filter(
            MemoryComputeSnapshot.source == source,
            MemoryComputeSnapshot.trade_date >= start,
        )
        .order_by(MemoryComputeSnapshot.trade_date.asc())
        .all()
    )
    return [(row.trade_date, row.payload or {}) for row in rows]


def _history_with_current(
    history: list[tuple[str, float | None]], current_day: str, current: float | None
) -> list[tuple[str, float]]:
    points = [
        (day, float(value))
        for day, value in history
        if value is not None and math.isfinite(float(value))
    ]
    if current is not None and math.isfinite(float(current)):
        if points and points[-1][0] == current_day:
            points[-1] = (current_day, float(current))
        elif not points or points[-1][0] < current_day:
            points.append((current_day, float(current)))
    points.sort(key=lambda item: item[0])
    return points


def _change_pct_from_history(
    history: list[tuple[str, float]], window_days: int
) -> float | None:
    if len(history) < 2:
        return None
    latest_day = date.fromisoformat(history[-1][0])
    latest_value = history[-1][1]
    target = latest_day - timedelta(days=window_days)
    base: float | None = None
    for day, value in history:
        if date.fromisoformat(day) <= target:
            base = value
        else:
            break
    if base is None or base <= 0:
        return None
    return round((latest_value / base - 1) * 100, 2)


def _gpu_snapshot_payload(
    runpod: list[dict[str, Any]] | None,
    lam: list[dict[str, Any]] | None,
    compshare: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    return {
        "runpod": {
            row["model"]: row["price"] for row in (runpod or [])
        },
        "lambda": {
            row["model"]: row["price"] for row in (lam or [])
        },
        "compshare": {
            row["id"]: {
                "on_demand": row["on_demand"],
                "preemptible": row.get("preemptible"),
            }
            for row in (compshare or [])
        },
    }


def _provider_history(
    gpu_history: list[tuple[str, dict[str, Any]]],
    provider: str,
    key: str,
    current_day: str,
    current_price: float | None,
) -> list[tuple[str, float]]:
    points: list[tuple[str, float | None]] = []
    for day, payload in gpu_history:
        block = payload.get(provider) if isinstance(payload, dict) else None
        if isinstance(block, dict):
            value = block.get(key)
            if isinstance(value, dict):
                value = value.get("on_demand")
            points.append((day, _to_float(value)))
    return _history_with_current(points, current_day, current_price)


def _build_overseas_rows(
    provider: str,
    rows: list[dict[str, Any]] | None,
    gpu_history: list[tuple[str, dict[str, Any]]],
    current_day: str,
) -> list[dict[str, Any]]:
    built: list[dict[str, Any]] = []
    for row in rows or []:
        model = row["model"]
        price = float(row["price"])
        history = _provider_history(
            gpu_history, provider, model, current_day, price
        )
        built.append(
            {
                "model": model,
                "price": price,
                "currency": row.get("currency") or "USD",
                "vram": row.get("vram"),
                "change_7d_pct": _change_pct_from_history(history, 7),
                "change_30d_pct": _change_pct_from_history(history, 30),
            }
        )
    return built


def _build_domestic_rows(
    rows: list[dict[str, Any]] | None,
    gpu_history: list[tuple[str, dict[str, Any]]],
    current_day: str,
) -> list[dict[str, Any]]:
    built: list[dict[str, Any]] = []
    for row in rows or []:
        card_id = row["id"]
        history = _provider_history(
            gpu_history, "compshare", card_id, current_day, row["on_demand"]
        )
        built.append(
            {
                **row,
                "change_7d_pct": _change_pct_from_history(history, 7),
                "change_30d_pct": _change_pct_from_history(history, 30),
            }
        )
    return built


def _subscore(
    sub_id: str,
    weight: int,
    score: float | None,
    **extra: Any,
) -> dict[str, Any]:
    available = score is not None
    payload: dict[str, Any] = {
        "id": sub_id,
        "weight": weight,
        "score": round(score, 1) if score is not None else None,
        "available": available,
    }
    payload.update(extra)
    return payload


def build_tightness(
    domestic_rows: list[dict[str, Any]],
    overseas_runpod: list[dict[str, Any]],
    gpu_history: list[tuple[str, dict[str, Any]]],
    current_day: str,
    demand: dict[str, Any] | None,
    fx_rate: float | None,
) -> dict[str, Any]:
    """合成中国算力现货紧张度 0–100（分项缺失时重新归一化权重）。"""
    subscores: list[dict[str, Any]] = []

    # 1) 国内租价动量：重点型号近 7 日（不足则 30 日）按量单卡价平均变动。
    momentum_window: int | None = None
    changes_7: list[float] = []
    changes_30: list[float] = []
    for card_id in _RENT_MOMENTUM_MODELS:
        row = next((item for item in domestic_rows if item.get("id") == card_id), None)
        if row is None:
            continue
        history = _provider_history(
            gpu_history, "compshare", card_id, current_day, row.get("on_demand")
        )
        chg7 = _change_pct_from_history(history, 7)
        chg30 = _change_pct_from_history(history, 30)
        if chg7 is not None:
            changes_7.append(chg7)
        if chg30 is not None:
            changes_30.append(chg30)
    if len(changes_7) >= 2:
        momentum_window = 7
        avg_change = statistics.fmean(changes_7)
    elif len(changes_30) >= 2:
        momentum_window = 30
        avg_change = statistics.fmean(changes_30)
    else:
        avg_change = None
    momentum_score = (
        _clamp(50 + avg_change * 2.5) if avg_change is not None else None
    )
    subscores.append(
        _subscore(
            "rent_momentum",
            35,
            momentum_score,
            value=round(avg_change, 2) if avg_change is not None else None,
            window_days=momentum_window,
            sample_count=len(changes_7) if momentum_window == 7 else len(changes_30),
        )
    )

    # 2) 供给宽松度：抢占式相对按量折扣中位数（折扣越大越宽松）。
    discounts = [
        float(row["preemptible_discount_pct"])
        for row in domestic_rows
        if isinstance(row.get("preemptible_discount_pct"), (int, float))
    ]
    median_discount = statistics.median(discounts) if discounts else None
    discount_score = (
        _clamp((50 - median_discount) / 50 * 100)
        if median_discount is not None
        else None
    )
    subscores.append(
        _subscore(
            "supply_discount",
            25,
            discount_score,
            value=round(median_discount, 2)
            if median_discount is not None
            else None,
            sample_count=len(discounts),
        )
    )

    # 3) 国内外价差：RTX 4090 国内按量价（折美元） / RunPod 4090 标价。
    domestic_4090 = next(
        (item for item in domestic_rows if item.get("id") == "rtx4090"), None
    )
    overseas_4090 = next(
        (item for item in overseas_runpod if item.get("model") == "RTX 4090"), None
    )
    spread_ratio = None
    domestic_usd = None
    overseas_usd = None
    if (
        domestic_4090
        and overseas_4090
        and fx_rate
        and fx_rate > 0
        and overseas_4090.get("price")
    ):
        domestic_usd = round(float(domestic_4090["on_demand"]) / fx_rate, 4)
        overseas_usd = float(overseas_4090["price"])
        spread_ratio = round(domestic_usd / overseas_usd, 4)
    spread_score = (
        _clamp((spread_ratio - 0.3) / (1.0 - 0.3) * 100)
        if spread_ratio is not None
        else None
    )
    subscores.append(
        _subscore(
            "domestic_spread",
            15,
            spread_score,
            value=spread_ratio,
            domestic_cny=domestic_4090.get("on_demand") if domestic_4090 else None,
            domestic_usd=domestic_usd,
            overseas_usd=overseas_usd,
            fx_rate=fx_rate,
            model="RTX 4090",
        )
    )

    # 4) 需求代理：A 股算力链 20 日相对沪深 300 平均超额。
    avg_relative = None
    if isinstance(demand, dict):
        avg_relative = demand.get("avg_relative_20d_pct")
    demand_score = (
        _clamp(50 + float(avg_relative) * 2.5)
        if isinstance(avg_relative, (int, float))
        else None
    )
    subscores.append(
        _subscore(
            "demand_proxy",
            15,
            demand_score,
            value=round(float(avg_relative), 2)
            if isinstance(avg_relative, (int, float))
            else None,
            rows=(demand or {}).get("rows", []) if isinstance(demand, dict) else [],
            index=(demand or {}).get("index") if isinstance(demand, dict) else None,
            lookback_days=_DEMAND_LOOKBACK,
        )
    )

    # 5) 库存/售罄：公开数据源缺失。
    subscores.append(
        _subscore("inventory", 10, None, reason="public_unavailable")
    )

    available = [
        item
        for item in subscores
        if item.get("available") and item.get("score") is not None
    ]
    available_weight = sum(int(item["weight"]) for item in available)
    score = (
        round(
            sum(float(item["score"]) * int(item["weight"]) for item in available)
            / available_weight,
            1,
        )
        if available_weight > 0
        else None
    )
    confidence = round(available_weight / _TIGHTNESS_TOTAL_WEIGHT * 100, 1)
    if score is None:
        level = "unknown"
    elif score < 35:
        level = "loose"
    elif score > 65:
        level = "tight"
    else:
        level = "balanced"
    return {
        "score": score,
        "level": level,
        "confidence": confidence,
        "available_weight": available_weight,
        "total_weight": _TIGHTNESS_TOTAL_WEIGHT,
        "subscores": subscores,
    }


def _source_entry(
    source_id: str,
    name: str,
    url: str,
    cadence: str,
    latest: str | None,
    status: str,
) -> dict[str, Any]:
    return {
        "id": source_id,
        "name": name,
        "url": url,
        "cadence": cadence,
        "latest": latest,
        "status": status,
    }


def build_payload(
    db: Session,
    *,
    force: bool = False,
) -> dict[str, Any]:
    with _lock:
        cfm_home, cfm_status = _load_cached(
            "raw:cfm_home", _fetch_cfm_home, force=force
        )
        cfm_items, items_status = _load_cached(
            "raw:cfm_items", _fetch_cfm_items, force=force
        )
        tf_dram, tf_dram_status = _load_cached(
            "raw:tf_dram", _fetch_trendforce_dram, force=force
        )
        tf_wafer, tf_wafer_status = _load_cached(
            "raw:tf_wafer", _fetch_trendforce_wafer, force=force
        )
        runpod, runpod_status = _load_cached(
            "raw:runpod", _fetch_runpod, force=force
        )
        lambda_rows, lambda_status = _load_cached(
            "raw:lambda", _fetch_lambda, force=force
        )
        compshare, compshare_status = _load_cached(
            "raw:compshare", _fetch_compshare, force=force
        )
        fx, fx_status = _load_cached("raw:fx", _fetch_fx, force=force)
        demand, demand_status = _load_cached(
            "raw:demand", _fetch_demand, force=force
        )
        memory_stock, mu_status = _load_cached(
            "raw:mu", _fetch_memory_stock, force=force
        )

        current_day = today_cn().isoformat()
        if runpod_status == "fresh" or lambda_status == "fresh" or compshare_status == "fresh":
            _upsert_snapshot(
                db,
                current_day,
                "gpu",
                _gpu_snapshot_payload(runpod, lambda_rows, compshare),
            )
        elif runpod or lambda_rows or compshare:
            existing = (
                db.query(MemoryComputeSnapshot)
                .filter(
                    MemoryComputeSnapshot.trade_date == current_day,
                    MemoryComputeSnapshot.source == "gpu",
                )
                .first()
            )
            if existing is None:
                _upsert_snapshot(
                    db,
                    current_day,
                    "gpu",
                    _gpu_snapshot_payload(runpod, lambda_rows, compshare),
                )

        gpu_history = _load_snapshot_history(db, "gpu", days_back=60)
        overseas_runpod = _build_overseas_rows(
            "runpod", runpod, gpu_history, current_day
        )
        overseas_lambda = _build_overseas_rows(
            "lambda", lambda_rows, gpu_history, current_day
        )
        domestic_rows = _build_domestic_rows(
            compshare, gpu_history, current_day
        )

        fx_rate = _to_float((fx or {}).get("rate"))
        tightness = build_tightness(
            domestic_rows=domestic_rows,
            overseas_runpod=overseas_runpod,
            gpu_history=gpu_history,
            current_day=current_day,
            demand=demand if isinstance(demand, dict) else None,
            fx_rate=fx_rate,
        )
        if tightness.get("score") is not None:
            _upsert_snapshot(
                db,
                current_day,
                "tightness",
                {
                    "score": tightness["score"],
                    "confidence": tightness["confidence"],
                    "level": tightness["level"],
                    "subscores": {
                        item["id"]: item["score"]
                        for item in tightness["subscores"]
                    },
                },
            )
        tightness_history = _load_snapshot_history(db, "tightness", days_back=180)
        tightness["history"] = {
            "dates": [day for day, _ in tightness_history],
            "values": [
                _to_float(payload.get("score"))
                for _, payload in tightness_history
            ],
        }
        tightness["history"]["values"] = [
            value for value in tightness["history"]["values"]
        ]

        # 内存部分
        cfm_tables = (cfm_home or {}).get("tables") or []
        cfm_indices = (cfm_home or {}).get("indices") or {}
        index_summary: dict[str, Any] = {}
        for index_id in ("dram", "nand"):
            points = cfm_indices.get(index_id) or []
            values = [point["value"] for point in points]
            latest = values[-1] if values else None
            prior = values[-2] if len(values) > 1 else None
            delta_pct = (
                round((latest / prior - 1) * 100, 2)
                if latest is not None and prior not in (None, 0)
                else None
            )
            index_summary[index_id] = {
                "dates": [point["date"] for point in points],
                "values": values,
                "latest": latest,
                "latest_date": points[-1]["date"] if points else None,
                "delta_pct": delta_pct,
            }

        cfm_latest = next(
            (
                table.get("as_of")
                for table in cfm_tables
                if table.get("as_of")
            ),
            None,
        )
        memory_items: list[dict[str, Any]] = []
        for item in _CFM_ITEM_DEFS:
            rows = (cfm_items or {}).get(item["id"]) or []
            if not rows:
                continue
            values = [row["value"] for row in rows]
            latest = values[-1]
            prior = values[-2] if len(values) > 1 else None
            memory_items.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "cadence": item["cadence"],
                    "unit": "USD",
                    "dates": [row["date"] for row in rows],
                    "values": values,
                    "latest": latest,
                    "latest_date": rows[-1]["date"],
                    "delta_pct": round((latest / prior - 1) * 100, 2)
                    if prior not in (None, 0)
                    else None,
                }
            )

        cross_check_tables: list[dict[str, Any]] = []
        if tf_dram:
            cross_check_tables.append({"id": "tf_dram_spot", "rows": tf_dram})
        if tf_wafer:
            cross_check_tables.append({"id": "tf_wafer_spot", "rows": tf_wafer})

        as_of = current_day
        for table in cfm_tables:
            if table.get("as_of"):
                as_of = str(table["as_of"])[:10]
                break

        sources = [
            _source_entry(
                "cfm",
                "CFM闪存市场 · 报价中心",
                _CFM_URL,
                "daily/weekly/monthly",
                cfm_latest,
                cfm_status,
            ),
            _source_entry(
                "cfm_items",
                "CFM闪存市场 · 单品历史",
                _CFM_URL,
                "daily/weekly/monthly",
                cfm_latest,
                items_status,
            ),
            _source_entry(
                "trendforce",
                "TrendForce · DRAM/Flash 现货",
                _TRENDFORCE_DRAM_URL,
                "daily/weekly",
                None,
                tf_dram_status if tf_dram_status != "missing" else tf_wafer_status,
            ),
            _source_entry(
                "runpod",
                "RunPod · GPU 定价",
                _RUNPOD_URL,
                "intraday",
                current_day if runpod_status != "missing" else None,
                runpod_status,
            ),
            _source_entry(
                "lambda",
                "Lambda · GPU 定价",
                _LAMBDA_URL,
                "intraday",
                current_day if lambda_status != "missing" else None,
                lambda_status,
            ),
            _source_entry(
                "compshare",
                "优云智算 Compshare · 价格列表",
                _COMPSHARE_URL,
                "intraday",
                current_day if compshare_status != "missing" else None,
                compshare_status,
            ),
            _source_entry(
                "tencent",
                "腾讯财经 · A股算力链",
                "https://gu.qq.com/",
                "daily",
                current_day if demand_status != "missing" else None,
                demand_status,
            ),
            _source_entry(
                "nasdaq",
                "Nasdaq · MU 历史行情",
                "https://www.nasdaq.com/",
                "daily",
                (memory_stock or {}).get("latest_date")
                if isinstance(memory_stock, dict)
                else None,
                mu_status,
            ),
            _source_entry(
                "fx",
                "腾讯财经 · USD/CNY",
                "https://gu.qq.com/",
                "realtime",
                current_day if fx_status != "missing" else None,
                fx_status,
            ),
        ]
        available_sources = [
            source for source in sources if source["status"] != "missing"
        ]
        coverage = {
            "trading_days": len(available_sources),
            "target": len(sources),
            "complete": len(available_sources) == len(sources),
        }
        group = _require_group(MEMORY_COMPUTE_GROUP_ID)
        return {
            "group": group.id,
            "group_label": group.label,
            "scope": "全球内存价格、英伟达算力价格与中国算力现货紧张度代理",
            "as_of": as_of,
            "dates": index_summary.get("dram", {}).get("dates", []),
            "coverage": coverage,
            "memory": {
                "indices": index_summary,
                "tables": cfm_tables,
                "items": memory_items,
                "cross_check": {
                    "tables": cross_check_tables,
                    "aux_stock": memory_stock
                    if isinstance(memory_stock, dict)
                    else None,
                },
            },
            "gpu": {
                "overseas": {
                    "runpod": overseas_runpod,
                    "lambda": overseas_lambda,
                },
                "domestic": domestic_rows,
            },
            "tightness": tightness,
            "sources": sources,
        }


def get_curve_payload(
    db: Session,
    group_id: str,
    days: int = 90,
    *,
    force: bool = False,
) -> dict[str, Any]:
    _require_group(group_id)
    return build_payload(db, force=force)
