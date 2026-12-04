"""跟踪指数涨跌榜:ETF之家指数 ETF 列表,按跟踪指数聚合日涨幅。

同一跟踪指数常有多只 ETF,单只 ETF 的日涨幅含折溢价噪声,取组内中位数作为
该指数当日涨幅;无收盘价(停牌/未上市)的 ETF 不参与。
"""

from __future__ import annotations

import logging
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from src.platform.marketdata.collectors.market_http import market_get

logger = logging.getLogger(__name__)

_URL = "http://www.etf.group/data/api1.php"
_HOST_KEY = "etf.group"
# 服务端固定每页 999 条,limit 参数不生效,翻页只认 page。
_PAGE_SIZE = 999
_MAX_PAGES = 4
_HEADERS = {
    "Referer": "http://www.etf.group/data/list1.html",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
}

# 东财搜索/行情链接:指数名先经代码搜索表换成 (market, code),再走通用行情页。
_SEARCH_URL = "https://search-codetable.eastmoney.com/codetable/search/web"
_SEARCH_HOST_KEY = "search-codetable.eastmoney.com"
_SEARCH_HEADERS = {
    "Referer": "https://quote.eastmoney.com/",
    "User-Agent": _HEADERS["User-Agent"],
}
_QUOTE_UNIFY = "https://quote.eastmoney.com/unify/r/{market}.{code}"

# 东财代码搜索表没有的指数,依次回落到国证官网检索与必应结果页。
_CNI_SEARCH_URL = "https://www.cnindex.com.cn/index/search"
_CNI_HOST_KEY = "cnindex.com.cn"
_CNI_DETAIL_URL = (
    "https://www.cnindex.com.cn/module/index-detail.html?act_menu=1&indexCode={code}"
)
_BING_SEARCH_URL = "https://cn.bing.com/search?q={keyword}"
# 官网搜索接口不开放/被反爬的指数,补充人工核对过的官方页面(键为去掉“指数”的名称)。
_INDEX_PAGE_OVERRIDES = {
    "标普中国A股大盘红利低波50": (
        "https://www.spglobal.com/spdji/zh/indices/dividends-factors/"
        "sp-china-a-share-largecap-low-volatility-high-dividend-50-index/"
    ),
}
_LINK_TTL_S = 24 * 3600
_link_cache: dict[str, tuple[float, str]] = {}
_link_lock = threading.Lock()


class EtfIndexRankError(RuntimeError):
    pass


def _to_pct(rate: Any) -> float | None:
    try:
        value = float(rate)
    except (TypeError, ValueError):
        return None
    if value != value:  # NaN
        return None
    return round(value / 100.0 - 100.0, 2)


def _fetch_rows() -> list[dict]:
    rows: list[dict] = []
    for page in range(1, _MAX_PAGES + 1):
        payload = market_get(
            _URL,
            host_key=_HOST_KEY,
            params={"page": page},
            headers=_HEADERS,
            parse="json",
            min_interval_s=0.8,
            timeout=12.0,
            retries=1,
            log_label="跟踪指数涨跌榜",
        )
        if not isinstance(payload, dict):
            break
        block = payload.get("rows")
        items = block.get("item") if isinstance(block, dict) else None
        if not isinstance(items, list) or not items:
            break
        rows.extend(x for x in items if isinstance(x, dict))
        if len(items) < _PAGE_SIZE:
            break
    return rows


def _collect(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[float]] = {}
    scale_sum: dict[str, float] = {}
    seen: set[str] = set()
    for row in rows:
        code = str(row.get("code") or "").strip()
        index = str(row.get("index") or "").strip()
        if not code or not index or code in seen or not row.get("close"):
            continue
        pct = _to_pct(row.get("rate"))
        if pct is None:
            continue
        seen.add(code)
        groups.setdefault(index, []).append(pct)
        try:
            scale_sum[index] = scale_sum.get(index, 0.0) + max(float(row.get("scale") or 0.0), 0.0)
        except (TypeError, ValueError):
            pass

    return [
        {
            "index": index,
            "change_pct": round(statistics.median(rates), 2),
            "etf_count": len(rates),
            "scale": scale_sum.get(index, 0.0),
        }
        for index, rates in groups.items()
    ]


def _public(item: dict) -> dict:
    return {
        "index": item["index"],
        "change_pct": item["change_pct"],
        "etf_count": item["etf_count"],
    }


def _name_score(short_name: str, bases: tuple[str, ...]) -> float:
    short = (short_name or "").strip()
    if not short:
        return 0.0
    for base in bases:
        if not base:
            continue
        if short == base:
            return 1.0
        if short in base or base in short:
            return 0.9
    return 0.0


def _pick_index(payload: Any, bases: tuple[str, ...]) -> dict | None:
    block = payload.get("result") if isinstance(payload, dict) else None
    candidates = [
        row
        for row in (block or [])
        if isinstance(row, dict)
        and row.get("securityTypeName") == "指数"
        and row.get("code")
        and row.get("market") is not None
    ]
    if not candidates:
        return None
    best = max(
        candidates,
        key=lambda row: _name_score(str(row.get("shortName") or ""), bases),
    )
    return best if _name_score(str(best.get("shortName") or ""), bases) > 0 else None


def _pick_cni_row(payload: Any, bases: tuple[str, ...]) -> dict | None:
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("rows") if isinstance(data, dict) else None
    best: dict | None = None
    best_score = 0.0
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("indexcode"):
            continue
        score = max(
            _name_score(str(row.get("indexname") or ""), bases),
            _name_score(str(row.get("indexfullcname") or ""), bases),
        )
        if score > best_score:
            best, best_score = row, score
    return best


def _lookup_cni_url(bases: tuple[str, ...]) -> str | None:
    for keyword in dict.fromkeys(bases):
        payload = market_get(
            _CNI_SEARCH_URL,
            host_key=_CNI_HOST_KEY,
            method="POST",
            data={"content": keyword, "rows": "20", "pageNum": "1"},
            headers={"User-Agent": _HEADERS["User-Agent"]},
            parse="json",
            min_interval_s=0.2,
            timeout=8.0,
            retries=1,
            log_label="国证指数检索",
        )
        row = _pick_cni_row(payload, bases)
        if row:
            return _CNI_DETAIL_URL.format(code=row["indexcode"])
    return None


def _lookup_index_url(name: str) -> str:
    base = name[:-2] if name.endswith("指数") else name
    core = base
    for suffix in ("人民币", "美元", "港币"):
        if core.endswith(suffix) and len(core) > len(suffix):
            core = core[: -len(suffix)]
            break
    bases = (base,) if core == base else (base, core)
    override = _INDEX_PAGE_OVERRIDES.get(base)
    if override:
        return override
    keywords = [base, name]
    if core != base:
        keywords.append(core)
    if len(core) > 5:
        # 部分指数名带口径后缀(人民币/AH 等),缩短关键词仍能命中同一指数。
        keywords += [core[:5], core[:4]]
    for keyword in dict.fromkeys(keywords):
        payload = market_get(
            _SEARCH_URL,
            host_key=_SEARCH_HOST_KEY,
            params={"client": "web", "keyword": keyword, "pageIndex": 1, "pageSize": 20},
            headers=_SEARCH_HEADERS,
            parse="json",
            min_interval_s=0.05,
            timeout=8.0,
            retries=1,
            force_ipv4=True,
            log_label="东财指数检索",
        )
        row = _pick_index(payload, bases)
        if row:
            return _QUOTE_UNIFY.format(market=row["market"], code=row["code"])
    cni_url = _lookup_cni_url(bases)
    if cni_url:
        return cni_url
    return _BING_SEARCH_URL.format(keyword=quote(name))


def resolve_index_urls(names: list[str]) -> dict[str, str]:
    unique = [name for name in dict.fromkeys(names) if name]
    now = time.time()
    urls: dict[str, str] = {}
    pending: list[str] = []
    with _link_lock:
        for name in unique:
            hit = _link_cache.get(name)
            if hit and now - hit[0] < _LINK_TTL_S:
                urls[name] = hit[1]
            else:
                pending.append(name)
    if pending:
        with ThreadPoolExecutor(max_workers=min(8, len(pending))) as pool:
            resolved = list(pool.map(_lookup_index_url, pending))
        with _link_lock:
            for name, url in zip(pending, resolved):
                _link_cache[name] = (now, url)
        urls.update(dict(zip(pending, resolved)))
    return urls


def fetch_index_etfs(index: str) -> dict[str, Any]:
    """某个跟踪指数下全部 ETF 的代码/名称/日涨幅,按规模从大到小。"""
    name = (index or "").strip()
    if not name:
        raise EtfIndexRankError("缺少跟踪指数名称")
    rows = _fetch_rows()
    if not rows:
        raise EtfIndexRankError("ETF之家指数列表不可用")

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if str(row.get("index") or "").strip() != name:
            continue
        code = str(row.get("code") or "").strip()
        if not code or code in seen or not row.get("close"):
            continue
        pct = _to_pct(row.get("rate"))
        if pct is None:
            continue
        seen.add(code)
        try:
            scale = float(row.get("scale") or 0.0)
        except (TypeError, ValueError):
            scale = 0.0
        items.append(
            {
                "code": code,
                "name": str(row.get("name") or "").strip(),
                "change_pct": pct,
                "scale": scale,
            }
        )

    items.sort(key=lambda x: (-x["scale"], x["code"]))
    return {
        "index": name,
        "items": [
            {"code": x["code"], "name": x["name"], "change_pct": x["change_pct"]}
            for x in items
        ],
        "count": len(items),
    }


def fetch_index_rank(limit: int = 10) -> dict[str, Any]:
    limit = max(1, min(int(limit), 20))
    rows = _fetch_rows()
    if not rows:
        raise EtfIndexRankError("ETF之家指数列表不可用")
    items = _collect(rows)
    if not items:
        raise EtfIndexRankError("ETF之家指数列表无有效行情")

    ranked = sorted(items, key=lambda x: (-x["change_pct"], -x["scale"], x["index"]))
    gainers = [_public(x) for x in ranked if x["change_pct"] > 0][:limit]
    losers = [
        _public(x)
        for x in sorted(items, key=lambda x: (x["change_pct"], -x["scale"], x["index"]))
        if x["change_pct"] < 0
    ][:limit]
    urls = resolve_index_urls([x["index"] for x in gainers] + [x["index"] for x in losers])
    for item in gainers + losers:
        item["url"] = urls.get(item["index"]) or _SITE_SEARCH.format(
            keyword=quote(item["index"])
        )
    return {
        "gainers": gainers,
        "losers": losers,
        "index_count": len(items),
        "etf_count": sum(x["etf_count"] for x in items),
    }
