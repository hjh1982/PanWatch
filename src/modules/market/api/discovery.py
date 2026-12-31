import asyncio
import logging
import time

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.modules.market import etf_index_rank_service, market_breadth_service
from src.modules.market.market_breadth_service import MarketBreadthUnavailable
from src.platform.runtime.config import Settings
from src.platform.notifications.notifier import get_global_proxy
from src.platform.marketdata.collectors.discovery_collector import EastMoneyDiscoveryCollector
from src.platform.persistence.database import get_db
from src.platform.persistence.models import MarketScanSnapshot, Stock
from src.web.errors import api_error


router = APIRouter()

logger = logging.getLogger(__name__)


_cache: dict[str, tuple[float, object]] = {}


def _resolve_proxy() -> str:
    # Prefer UI-configured proxy, fallback to env settings.
    try:
        return (get_global_proxy() or "").strip() or (
            Settings().http_proxy or ""
        ).strip()
    except Exception:
        return ""


def _cache_get(key: str, ttl_s: int) -> object | None:
    now = time.time()
    hit = _cache.get(key)
    if not hit:
        return None
    ts, obj = hit
    if now - ts > ttl_s:
        return None
    return obj


def _cache_set(key: str, obj: object) -> None:
    _cache[key] = (time.time(), obj)


def _to_number(value) -> float | None:
    if value is None:
        return None
    try:
        n = float(value)
        if n != n:  # NaN
            return None
        return n
    except Exception:
        return None


def _pick_num(mapping: dict, keys: list[str]) -> float | None:
    for key in keys:
        if key in mapping:
            n = _to_number(mapping.get(key))
            if n is not None:
                return n
    return None


def _normalize_market(market: str) -> str:
    m = (market or "CN").strip().upper()
    return m if m in ("CN", "HK", "US") else "CN"


def _latest_snapshot_stocks(db: Session, market: str, limit: int = 120) -> list[dict]:
    mkt = _normalize_market(market)
    latest = (
        db.query(MarketScanSnapshot.snapshot_date)
        .filter(MarketScanSnapshot.stock_market == mkt)
        .order_by(MarketScanSnapshot.snapshot_date.desc())
        .first()
    )
    if not latest:
        return []
    rows = (
        db.query(MarketScanSnapshot)
        .filter(
            MarketScanSnapshot.stock_market == mkt,
            MarketScanSnapshot.snapshot_date == latest[0],
        )
        .order_by(MarketScanSnapshot.score_seed.desc(), MarketScanSnapshot.updated_at.desc())
        .limit(max(20, min(int(limit), 300)))
        .all()
    )
    out: list[dict] = []
    for row in rows:
        quote = row.quote if isinstance(row.quote, dict) else {}
        out.append(
            {
                "symbol": row.stock_symbol,
                "market": row.stock_market,
                "name": row.stock_name or row.stock_symbol,
                "price": _pick_num(quote, ["price", "current_price", "last", "close"]),
                "change_pct": _pick_num(quote, ["change_pct", "pct_change", "chg_pct"]),
                "turnover": _pick_num(quote, ["turnover", "amount", "turnover_value"]),
                "volume": _pick_num(quote, ["volume", "vol"]),
            }
        )
    return out


async def _hot_stocks_live_or_snapshot(
    *,
    collector: EastMoneyDiscoveryCollector,
    db: Session,
    market: str,
    mode: str,
    limit: int,
) -> list[dict]:
    mkt = _normalize_market(market)
    try:
        items = await collector.fetch_hot_stocks(market=mkt, mode=mode, limit=limit)
        data = [
            {
                "symbol": it.symbol,
                "market": it.market,
                "name": it.name,
                "price": it.price,
                "change_pct": it.change_pct,
                "turnover": it.turnover,
                "volume": it.volume,
            }
            for it in items
        ]
        if data:
            return data
    except Exception as e:
        logger.warning(f"discovery stocks live failed ({mkt}/{mode}): {type(e).__name__}: {e!r}")
    # Snapshot fallback: ensures UI is still usable when live source timeout/unavailable.
    return _latest_snapshot_stocks(db, mkt, limit=max(limit, 40))


def _watchlist_symbols(db: Session, market: str) -> set[str]:
    mkt = _normalize_market(market)
    rows = db.query(Stock.symbol).filter(Stock.market == mkt).all()
    return {str(x[0]).strip() for x in rows if x and x[0]}


def _avg(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return sum(vals) / len(vals)


def _sum(values: list[float]) -> float | None:
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return float(sum(vals))


def _build_synthetic_boards(
    *,
    market: str,
    stocks: list[dict],
    watchlist: set[str],
    limit: int,
) -> list[dict]:
    mkt = _normalize_market(market)
    if not stocks:
        return []
    # Keep a stable high-quality universe for synthetic themes.
    universe = stocks[: max(30, min(len(stocks), 120))]
    gainers = sorted(universe, key=lambda x: _to_number(x.get("change_pct")) or -999.0, reverse=True)
    turnover = sorted(universe, key=lambda x: _to_number(x.get("turnover")) or 0.0, reverse=True)
    volatility = sorted(universe, key=lambda x: abs(_to_number(x.get("change_pct")) or 0.0), reverse=True)
    watch_related = [x for x in universe if str(x.get("symbol") or "") in watchlist]

    def build_bucket(code: str, name: str, items: list[dict]) -> dict | None:
        if not items:
            return None
        top = items[: min(12, len(items))]
        return {
            "code": f"{mkt}_{code}",
            "name": name,
            "change_pct": _avg([_to_number(x.get("change_pct")) for x in top]),
            "change_amount": None,
            "turnover": _sum([_to_number(x.get("turnover")) for x in top]),
        }

    market_name = {"CN": "A股", "HK": "港股", "US": "美股"}.get(mkt, mkt)
    buckets = [
        build_bucket("GAINERS", f"{market_name}涨幅领先", gainers),
        build_bucket("TURNOVER", f"{market_name}成交额领先", turnover),
        build_bucket("VOLATILITY", f"{market_name}波动活跃", volatility),
        build_bucket("WATCHLIST", f"{market_name}自选关联", watch_related),
    ]
    result = [x for x in buckets if x]
    return result[: max(1, min(int(limit), 20))]


def _stocks_by_synthetic_board(
    *,
    code: str,
    market: str,
    stocks: list[dict],
    watchlist: set[str],
    limit: int,
) -> list[dict]:
    mkt = _normalize_market(market)
    suffix = code.replace(f"{mkt}_", "", 1)
    universe = stocks[: max(30, min(len(stocks), 160))]
    if suffix == "GAINERS":
        ranked = sorted(universe, key=lambda x: _to_number(x.get("change_pct")) or -999.0, reverse=True)
    elif suffix == "TURNOVER":
        ranked = sorted(universe, key=lambda x: _to_number(x.get("turnover")) or 0.0, reverse=True)
    elif suffix == "VOLATILITY":
        ranked = sorted(universe, key=lambda x: abs(_to_number(x.get("change_pct")) or 0.0), reverse=True)
    elif suffix == "WATCHLIST":
        ranked = [x for x in universe if str(x.get("symbol") or "") in watchlist]
        ranked = sorted(ranked, key=lambda x: _to_number(x.get("turnover")) or 0.0, reverse=True)
    else:
        ranked = []
    return ranked[: max(1, min(int(limit), 100))]


@router.get("/stocks")
async def get_hot_stocks(
    market: str = "CN",
    mode: str = "turnover",
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """Hot stocks for discovery.

    mode: turnover | gainers
    """

    market = _normalize_market(market)
    mode = (mode or "turnover").lower()
    if mode not in ("turnover", "gainers"):
        raise api_error(400, "discovery_mode_invalid", f"不支持的 mode: {mode}")

    key = f"stocks:{market}:{mode}:{int(limit)}"
    cached = _cache_get(key, ttl_s=45)
    if cached is not None:
        return cached

    proxy = _resolve_proxy() or None
    collector = EastMoneyDiscoveryCollector(proxy=proxy)
    data = await _hot_stocks_live_or_snapshot(
        collector=collector,
        db=db,
        market=market,
        mode=mode,
        limit=max(1, min(int(limit), 100)),
    )
    if not data:
        raise api_error(
            503,
            "hot_stocks_unavailable",
            "热门股票数据源不可用（实时源与本地快照均不可用）",
        )
    _cache_set(key, data)
    return data


def _market_map_item(it) -> dict:
    return {
        "symbol": it.symbol,
        "market": it.market,
        "name": it.name,
        "price": it.price,
        "change_pct": it.change_pct,
        "total_market_value": it.total_market_value,
        "industry": it.industry,
        "change_amount": it.change_amount,
        "amount": it.amount,
    }


def _aggregate_industries(items: list[dict]) -> list[dict]:
    """按东财二级行业聚合个股快照,供行业气泡图使用。

    行业气泡:大小=总市值合计;颜色=市值加权涨跌幅;另带成交额、成分股数量、
    领涨/领跌个股。缺失行业的个股归入「其他」,便于气泡图不丢标的。
    """
    groups: dict[str, list[dict]] = {}
    for it in items:
        name = (it.get("industry") or "").strip() or "其他"
        groups.setdefault(name, []).append(it)

    industries: list[dict] = []
    for name, members in groups.items():
        cap_sum = 0.0
        weighted_pct = 0.0
        weight_sum = 0.0
        amount_sum = 0.0
        up = down = flat = 0
        for m in members:
            cap = _to_number(m.get("total_market_value"))
            pct = _to_number(m.get("change_pct"))
            amt = _to_number(m.get("amount"))
            if cap is not None and cap > 0:
                cap_sum += cap
                if pct is not None:
                    weighted_pct += pct * cap
                    weight_sum += cap
            if amt is not None:
                amount_sum += amt
            if pct is not None:
                if pct > 0.005:
                    up += 1
                elif pct < -0.005:
                    down += 1
                else:
                    flat += 1

        # 加权涨跌幅:有市值权重用市值加权;否则退化为简单平均。
        if weight_sum > 0:
            industry_pct = weighted_pct / weight_sum
        else:
            pcts = [_to_number(m.get("change_pct")) for m in members]
            pcts = [p for p in pcts if p is not None]
            industry_pct = sum(pcts) / len(pcts) if pcts else None

        ranked = sorted(
            members,
            key=lambda x: _to_number(x.get("change_pct")) or -999.0,
            reverse=True,
        )
        leaders = [
            {"symbol": m.get("symbol"), "name": m.get("name"), "change_pct": m.get("change_pct")}
            for m in ranked[:3]
        ]
        laggards = [
            {"symbol": m.get("symbol"), "name": m.get("name"), "change_pct": m.get("change_pct")}
            for m in ranked[-3:][::-1]
        ]

        industries.append(
            {
                "name": name,
                "total_market_value": cap_sum or None,
                "change_pct": round(industry_pct, 4) if industry_pct is not None else None,
                "amount": amount_sum or None,
                "count": len(members),
                "up": up,
                "down": down,
                "flat": flat,
                "leaders": leaders,
                "laggards": laggards,
            }
        )

    industries.sort(key=lambda x: x.get("total_market_value") or 0.0, reverse=True)
    return industries


@router.get("/market-map")
async def get_market_map(market: str = "CN", limit: int = 400):
    """东财大盘星图:全市场涨跌家数 + 总市值前 N 的个股快照。"""

    market = _normalize_market(market)
    if market != "CN":
        raise api_error(400, "market_map_market_unsupported", "大盘星图目前仅支持 A 股")
    limit = max(20, min(int(limit), 1200))

    key = f"market_map:{market}:{limit}"
    cached = _cache_get(key, ttl_s=90)
    if cached is not None:
        return cached

    proxy = _resolve_proxy() or None
    collector = EastMoneyDiscoveryCollector(proxy=proxy)
    try:
        snapshot = await collector.fetch_market_map(market=market, limit=limit)
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as e:
        logger.warning(f"market_map connect timeout: {e!r}")
        raise api_error(
            503,
            "market_map_timeout",
            "大盘星图数据源连接超时（可能需要配置代理 http_proxy）",
        ) from e
    except Exception as e:
        logger.warning(f"market_map failed: {type(e).__name__}: {e!r}")
        raise api_error(503, "market_map_unavailable", "大盘星图数据源不可用") from e

    items = [
        _market_map_item(it)
        for it in snapshot.stocks
        if it.symbol and it.total_market_value
    ]
    if not items:
        raise api_error(503, "market_map_unavailable", "大盘星图数据源不可用")

    payload = {
        "items": items,
        "stats": {
            "total": snapshot.total,
            "up": snapshot.up,
            "flat": snapshot.flat,
            "down": snapshot.down,
            "amount": snapshot.amount,
            "market_value": snapshot.market_value,
            "amount_change": snapshot.amount_change,
            "as_of": snapshot.as_of,
        },
    }
    _cache_set(key, payload)
    return payload


@router.get("/industry-bubbles")
async def get_industry_bubbles(market: str = "CN"):
    """行业气泡图:全市场个股快照按东财二级行业聚合(大小=总市值,颜色=加权涨跌幅)。"""

    market = _normalize_market(market)
    if market != "CN":
        raise api_error(400, "market_map_market_unsupported", "行业气泡图目前仅支持 A 股")

    key = f"industry_bubbles:{market}"
    cached = _cache_get(key, ttl_s=90)
    if cached is not None:
        return cached

    proxy = _resolve_proxy() or None
    collector = EastMoneyDiscoveryCollector(proxy=proxy)
    try:
        snapshot = await collector.fetch_market_map(market=market, limit=6000)
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as e:
        logger.warning(f"industry bubbles connect timeout: {e!r}")
        raise api_error(
            503,
            "market_map_timeout",
            "行业气泡图数据源连接超时（可能需要配置代理 http_proxy）",
        ) from e
    except Exception as e:
        logger.warning(f"industry bubbles failed: {type(e).__name__}: {e!r}")
        raise api_error(503, "market_map_unavailable", "行业气泡图数据源不可用") from e

    items = [
        _market_map_item(it)
        for it in snapshot.stocks
        if it.symbol and it.total_market_value
    ]
    if not items:
        raise api_error(503, "market_map_unavailable", "行业气泡图数据源不可用")

    # 复用同一份全量快照给板块成分股下钻接口,避免二次抓取易抖动的行情源。
    _cache_set(f"market_map_full:{market}", items)

    payload = {
        "industries": _aggregate_industries(items),
        "stats": {
            "total": snapshot.total,
            "up": snapshot.up,
            "flat": snapshot.flat,
            "down": snapshot.down,
            "amount": snapshot.amount,
            "market_value": snapshot.market_value,
            "amount_change": snapshot.amount_change,
            "as_of": snapshot.as_of,
        },
    }
    _cache_set(key, payload)
    return payload


@router.get("/market-map/sector")
async def get_market_map_sector(industry: str = "", market: str = "CN"):
    """板块全量成分股(悬停详情用):按东财二级行业名称从全市场快照过滤。"""

    market = _normalize_market(market)
    name = (industry or "").strip()
    if market != "CN":
        raise api_error(400, "market_map_market_unsupported", "大盘星图目前仅支持 A 股")
    if not name:
        raise api_error(400, "market_map_industry_required", "缺少板块名称")

    key = f"market_map_sector:{market}:{name}"
    cached = _cache_get(key, ttl_s=90)
    if cached is not None:
        return cached

    proxy = _resolve_proxy() or None
    all_items = _cache_get(f"market_map_full:{market}", ttl_s=90)
    if all_items is None:
        collector = EastMoneyDiscoveryCollector(proxy=proxy)
        try:
            snapshot = await collector.fetch_market_map(market=market, limit=6000)
        except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as e:
            logger.warning(f"market_map sector connect timeout: {e!r}")
            raise api_error(
                503,
                "market_map_timeout",
                "大盘星图数据源连接超时（可能需要配置代理 http_proxy）",
            ) from e
        except Exception as e:
            logger.warning(f"market_map sector failed: {type(e).__name__}: {e!r}")
            raise api_error(503, "market_map_unavailable", "大盘星图数据源不可用") from e
        all_items = [
            _market_map_item(it)
            for it in snapshot.stocks
            if it.symbol and it.total_market_value
        ]
        if not all_items:
            raise api_error(503, "market_map_unavailable", "大盘星图数据源不可用")
        _cache_set(f"market_map_full:{market}", all_items)

    items = [
        it for it in all_items
        if (it.get("industry") or "").strip() == name
    ]
    payload = {"items": items[:500], "count": len(items)}
    _cache_set(key, payload)
    return payload


@router.get("/market-breadth")
async def get_market_breadth(db: Session = Depends(get_db)):
    """涨跌统计:东财全市场 A 股涨跌家数、涨跌幅分布与当日分时曲线。"""

    try:
        payload = await asyncio.to_thread(market_breadth_service.build_snapshot, db)
    except MarketBreadthUnavailable as e:
        logger.warning(f"market_breadth unavailable: {e!r}")
        raise api_error(503, "market_breadth_unavailable", "涨跌统计数据源不可用") from e
    except Exception as e:
        logger.warning(f"market_breadth failed: {type(e).__name__}: {e!r}")
        raise api_error(503, "market_breadth_unavailable", "涨跌统计数据源不可用") from e
    return payload


@router.get("/etf-index-rank")
async def get_etf_index_rank(limit: int = 10):
    """跟踪指数涨跌榜:按跟踪同一指数的 ETF 日涨幅中位数排序(ETF之家)。"""

    limit = max(1, min(int(limit), 20))
    key = f"etf_index_rank:{limit}"
    cached = _cache_get(key, ttl_s=60)
    if cached is not None:
        return cached

    try:
        payload = await asyncio.to_thread(
            etf_index_rank_service.fetch_index_rank, limit
        )
    except Exception as e:
        logger.warning(f"etf_index_rank failed: {type(e).__name__}: {e!r}")
        raise api_error(
            503, "etf_index_rank_unavailable", "跟踪指数涨跌榜数据源不可用"
        ) from e

    _cache_set(key, payload)
    return payload


@router.get("/etf-index-rank/etfs")
async def get_etf_index_etfs(index: str = ""):
    """某个跟踪指数下的 ETF 列表(代码/名称/日涨幅),供榜单点击查看。"""

    name = (index or "").strip()
    if not name:
        raise api_error(400, "etf_index_required", "缺少跟踪指数名称")

    key = f"etf_index_etfs:{name}"
    cached = _cache_get(key, ttl_s=60)
    if cached is not None:
        return cached

    try:
        payload = await asyncio.to_thread(
            etf_index_rank_service.fetch_index_etfs, name
        )
    except Exception as e:
        logger.warning(f"etf_index_etfs failed: {type(e).__name__}: {e!r}")
        raise api_error(
            503, "etf_index_etfs_unavailable", "跟踪指数 ETF 列表暂不可用"
        ) from e

    _cache_set(key, payload)
    return payload


@router.get("/boards")
async def get_hot_boards(
    market: str = "CN",
    mode: str = "gainers",
    limit: int = 12,
    db: Session = Depends(get_db),
):
    """Hot boards (industry) for discovery.

    mode: gainers | turnover
    """

    market = _normalize_market(market)
    mode = (mode or "gainers").lower()
    if mode not in ("gainers", "turnover", "hot"):
        raise api_error(400, "discovery_mode_invalid", f"不支持的 mode: {mode}")

    key = f"boards:{market}:{mode}:{int(limit)}"
    cached = _cache_get(key, ttl_s=60)
    if cached is not None:
        return cached

    proxy = _resolve_proxy() or None
    collector = EastMoneyDiscoveryCollector(proxy=proxy)
    data: list[dict] = []
    # CN: prefer real industry boards; HK/US: synthetic themed buckets from market hot pool.
    if market == "CN":
        try:
            items = await collector.fetch_hot_boards(market=market, mode=mode, limit=limit)
            data = [
                {
                    "code": it.code,
                    "name": it.name,
                    "change_pct": it.change_pct,
                    "change_amount": it.change_amount,
                    "turnover": it.turnover,
                }
                for it in items
            ]
        except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as e:
            logger.warning(f"discovery boards connect timeout: {e!r}")
        except Exception as e:
            logger.warning(f"discovery boards failed: {type(e).__name__}: {e!r}")

    if not data:
        stocks = await _hot_stocks_live_or_snapshot(
            collector=collector,
            db=db,
            market=market,
            mode="turnover" if mode == "turnover" else "gainers",
            limit=max(50, int(limit) * 10),
        )
        watchlist = _watchlist_symbols(db, market)
        data = _build_synthetic_boards(
            market=market,
            stocks=stocks,
            watchlist=watchlist,
            limit=limit,
        )
    if not data:
        raise api_error(503, "hot_boards_unavailable", "热门板块/主题数据源不可用")
    _cache_set(key, data)
    return data


@router.get("/boards/{board_code}/stocks")
async def get_board_stocks(
    board_code: str,
    mode: str = "gainers",
    limit: int = 20,
    market: str = "CN",
    db: Session = Depends(get_db),
):
    """Top stocks in a board."""

    code = (board_code or "").strip()
    if not code:
        raise api_error(400, "board_code_required", "缺少板块代码")

    mkt = _normalize_market(market)
    mode = (mode or "gainers").lower()
    if mode not in ("gainers", "turnover", "hot"):
        raise api_error(400, "discovery_mode_invalid", f"不支持的 mode: {mode}")

    key = f"board_stocks:{mkt}:{code}:{mode}:{int(limit)}"
    cached = _cache_get(key, ttl_s=60)
    if cached is not None:
        return cached

    if code.startswith(("CN_", "HK_", "US_")):
        proxy = _resolve_proxy() or None
        collector = EastMoneyDiscoveryCollector(proxy=proxy)
        market_from_code = code.split("_", 1)[0]
        stocks = await _hot_stocks_live_or_snapshot(
            collector=collector,
            db=db,
            market=market_from_code,
            mode="turnover" if mode == "turnover" else "gainers",
            limit=max(80, int(limit) * 8),
        )
        watchlist = _watchlist_symbols(db, market_from_code)
        data = _stocks_by_synthetic_board(
            code=code,
            market=market_from_code,
            stocks=stocks,
            watchlist=watchlist,
            limit=limit,
        )
        _cache_set(key, data)
        return data

    proxy = _resolve_proxy() or None
    collector = EastMoneyDiscoveryCollector(proxy=proxy)
    try:
        items = await collector.fetch_board_stocks(
            board_code=code, mode=mode, limit=limit
        )
    except (httpx.ConnectTimeout, httpx.ConnectError, httpx.ProxyError) as e:
        logger.warning(f"discovery board_stocks connect timeout: {e!r}")
        raise api_error(
            503,
            "board_stocks_timeout",
            "板块成分股数据源连接超时（可能需要配置代理 http_proxy）",
        ) from e
    except Exception as e:
        logger.warning(f"discovery board_stocks failed: {type(e).__name__}: {e!r}")
        raise api_error(503, "board_stocks_unavailable", "板块成分股数据源不可用") from e
    data = [
        {
            "symbol": it.symbol,
            "market": "CN",
            "name": it.name,
            "price": it.price,
            "change_pct": it.change_pct,
            "turnover": it.turnover,
            "volume": it.volume,
        }
        for it in items
    ]
    _cache_set(key, data)
    return data
