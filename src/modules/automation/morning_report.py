"""每日晨报 Agent — 移植自 share/task/daily_report_push.py。

盘前抓取隔夜全球市场数据 → AI 按晨报模板生成 → 生成 PanWatch 公开报告页
→ Bark 推送报告链接（分组「晨报」，副标题为一句话提要）；未配置公开地址时回退纯文本。
数据源优先使用本地行情/快讯/关键词搜索/统计服务，缺失时回退新浪行情、新浪7x24、
东财（两融）、akshare（A股复盘）；煤炭监管另抓国家矿山安全监察局、国际煤炭网；
市场小作文取韭研公社「八卦猫」盘面传闻帖 + 本地关键词新闻；生猪能繁母猪含
农业农村部官方口径与上海钢联（Mysteel）第三方样本口径。
无法获取的项按模板标注「暂未获取」，禁止编造。
"""

import asyncio
import datetime
import html as html_lib
import logging
import re

from src.modules.automation import morning_page
from src.modules.automation.base import AgentContext, AnalysisResult, BaseAgent
from src.modules.research.analysis_history import save_analysis
from src.platform.marketdata.collectors.market_http import market_get
from src.platform.notifications import bark
from src.platform.notifications.channels import resolve_bark_channel
from src.platform.scheduling.trading_calendar import is_trading_day

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是A股盘前策略分析师。以下是程序抓取的真实行情数据，请据此生成今日A股晨报。
硬性要求：
1. 严格只用下方提供的数据，不得编造任何数字、行情或新闻；下方没有的信息一律标“暂未获取”。
2. 输出为「适合手机推送的纯文本」，可以用 `**` 包围标题行来加粗（如 `**一、隔夜全球市场**`），不要用其他 Markdown 符号（不要 #、-、|）。
3. 第一行输出一句话晨报提要（25字内，作为通知副标题，例如：美股收涨、金价大涨，关注贵金属与算力）；空一行后输出正文。正文不要再重复日期标题。
4. 正文排版：
⚠️ 基于公开信息整理，不构成投资建议

**一、隔夜全球市场**
· 美股：三大指数涨跌幅，科技股与中概股含涨跌幅与影响简析
· 商品：金/油/铜涨跌幅与影响简析
· 汇率：离岸/在岸人民币、美元指数（缺失标暂未获取）
· 日经225：涨跌幅与影响简析

**二、盘前必读新闻**
· 快讯：重要快讯+一句解读；无则写"暂未获取"

**三、昨日A股复盘**
· 两融：两融余额与较前日变化、融资余额、融券余额（缺失标暂未获取）
· 成交与情绪：成交额、领涨领跌板块、情绪

**四、商品与产业**
· 动力煤：CCI价格、矿难/事故、行业政策与监管风向
· 电解铝：沪铝价格、社会库存、监管风向
· 生猪：外三元猪价与猪粮比、能繁母猪存栏（含官方与第三方样本口径）、收储/产能政策动向

**五、市场小作文**
· 传闻主题：内容（2~8字主题，3~5条；仅可使用下方提供的传闻素材，必须注明“未经证实，以公司公告/官方信息为准”，已澄清或辟谣的注明；不足则写"近24小时暂无市场小作文"）

**六、今日关注与策略**
（一两段预判和细分板块提示，结合动力煤、电解铝、生猪产业动态）

以上内容由AI生成，仅供参考，不构成投资建议

5. 正文控制在1000字以内；除第六部分用连贯段落外，每个要点必须写成「· 主题：内容」，主题控制在 2~8 个字（如「· 美股：三大指数…」），便于程序转成「主题/内容」两列表格。"""

_SINA_HEADERS = {"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}
_ZHIBO_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/7x24/"}
_PAGE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}
_CN_TZ = datetime.timezone(datetime.timedelta(hours=8))

US_INDICES = [(".DJI", "道琼斯", "gb_dia"), (".IXIC", "纳斯达克", "gb_qqq"), ("SPY", "标普500", "gb_spy")]
US_TECHS = [("NVDA", "英伟达", "gb_nvda"), ("AAPL", "苹果", "gb_aapl"), ("MSFT", "微软", "gb_msft"),
            ("TSLA", "特斯拉", "gb_tsla"), ("GOOGL", "谷歌", "gb_googl"), ("AMD", "AMD", "gb_amd"),
            ("ANT", "Anthropic", "gb_ant")]
CN_STOCKS = [("BABA", "阿里巴巴", "gb_baba"), ("PDD", "拼多多", "gb_pdd"), ("JD", "京东", "gb_jd"), ("NTES", "网易", "gb_ntes")]


def _sina_hq(codes: list[str]) -> dict[str, list[str]]:
    text = market_get(
        "https://hq.sinajs.cn/list=" + ",".join(codes),
        host_key="hq.sinajs.cn", headers=_SINA_HEADERS, encoding="gb18030",
        trust_env=False, log_label="晨报新浪行情",
    )
    out: dict[str, list[str]] = {}
    for line in (text or "").strip().splitlines():
        m = re.match(r'var hq_str_(\w+)="(.*)";', line.strip())
        if m and m.group(2):
            out[m.group(1)] = m.group(2).split(",")
    return out


def _local_quotes(symbols: list[str], market: str) -> dict[str, dict]:
    try:
        from src.platform.marketdata.marketdata_client import md_quote_rows

        rows = md_quote_rows(symbols, market)
    except Exception:
        logger.exception("晨报读取本地行情失败")
        return {}
    return {row.get("symbol"): row for row in rows or [] if row.get("symbol")}


def _local_commodities() -> list[dict]:
    try:
        from src.modules.market.api import market as market_api

        return market_api.build_commodities() or []
    except Exception:
        logger.exception("晨报读取本地商品行情失败")
        return []


def _fmt_commodity(name: str, price, pct: float | None) -> str | None:
    try:
        price_num = float(price)
    except (TypeError, ValueError):
        return None
    if pct is None or pct != pct:
        return f"{name} {price_num:g}"
    return f"{name} {price_num:g} ({pct:+.2f}%)"


def _fetch_us_market():
    specs = US_INDICES + US_TECHS + CN_STOCKS
    local = _local_quotes([sym for sym, _, _ in specs], "US")
    missing = [
        legacy
        for sym, _, legacy in specs
        if not (
            local.get(sym)
            and local[sym].get("current_price") is not None
            and local[sym].get("change_pct") is not None
        )
    ]
    sina: dict[str, list[str]] = {}
    if missing:
        try:
            sina = _sina_hq(missing)
        except Exception:
            logger.warning("晨报新浪美股兜底失败", exc_info=True)

    def quote_pair(local_sym: str, legacy: str):
        row = local.get(local_sym)
        if row and row.get("current_price") is not None and row.get("change_pct") is not None:
            return "local", float(row["current_price"]), float(row["change_pct"])
        f = sina.get(legacy)
        if f and f[0]:
            return "sina", f[1], f[2]
        return None

    lines = []
    for sym, name, legacy in US_INDICES:
        q = quote_pair(sym, legacy)
        if q and q[0] == "local":
            lines.append(f"{name} {q[2]:+.2f}%（来源：本地行情）")
        elif q:
            lines.append(f"{name} {q[2]}%（来源：新浪行情）")
        else:
            lines.append(f"{name} 暂未获取")
    tech = []
    for sym, name, legacy in US_TECHS:
        q = quote_pair(sym, legacy)
        if q and q[0] == "local":
            tech.append(f"{name} {q[1]:.2f} ({q[2]:+.2f}%)")
        elif q:
            tech.append(f"{name} {q[1]} ({q[2]}%)")
        else:
            tech.append(f"{name} 暂未获取")
    cns = []
    for sym, name, legacy in CN_STOCKS:
        q = quote_pair(sym, legacy)
        if q and q[0] == "local":
            cns.append(f"{name} {q[1]:.2f} ({q[2]:+.2f}%)")
        elif q:
            cns.append(f"{name} {q[1]} ({q[2]}%)")
        else:
            cns.append(f"{name} 暂未获取")
    return lines, tech, cns


def _fetch_commodities():
    local = {q.get("symbol"): q for q in _local_commodities() if q.get("symbol")}
    local_xau = local.get("XAU")
    has_xau = bool(local_xau and local_xau.get("current_price") is not None)
    codes = ["hf_GC", "hf_CL", "hf_HG"] + ([] if has_xau else ["hf_XAU"])
    try:
        d = _sina_hq(codes)
    except Exception:
        logger.warning("晨报新浪商品兜底失败", exc_info=True)
        d = {}
    lines = []
    for code, default_name in (("hf_GC", "纽约黄金"), ("hf_CL", "纽约原油"), ("hf_HG", "美铜")):
        f = d.get(code)
        if not f or not f[0]:
            lines.append(f"{default_name} 暂未获取")
            continue
        try:
            pct = (float(f[0]) - float(f[7])) / float(f[7]) * 100
        except (ValueError, ZeroDivisionError):
            pct = float("nan")
        name = f[13] if len(f) > 13 and f[13] else default_name
        lines.append(_fmt_commodity(name, f[0], pct) or f"{name} 暂未获取")
    if has_xau:
        lines.append(
            _fmt_commodity("伦敦金现货", local_xau["current_price"], local_xau.get("change_pct"))
            or "伦敦金现货 暂未获取"
        )
    else:
        f = d.get("hf_XAU")
        if f and f[0]:
            try:
                pct = (float(f[0]) - float(f[7])) / float(f[7]) * 100
            except (ValueError, ZeroDivisionError):
                pct = float("nan")
            name = f[13] if len(f) > 13 and f[13] else "伦敦金现货"
            lines.append(_fmt_commodity(name, f[0], pct) or f"{name} 暂未获取")
        else:
            lines.append("伦敦金现货 暂未获取")
    return lines  # 纽约黄金 / 纽约原油 / 美铜 / 伦敦金现货


def _fetch_fx():
    local = {q.get("symbol"): q for q in _local_commodities() if q.get("symbol")}
    cnh_local = local.get("CNH")
    has_cnh = bool(cnh_local and cnh_local.get("current_price") is not None)
    codes = ["fx_susdcny"] + ([] if has_cnh else ["fx_susdcnh"])
    try:
        d = _sina_hq(codes)
    except Exception:
        logger.warning("晨报新浪汇率兜底失败", exc_info=True)
        d = {}
    lines = []
    if has_cnh:
        lines.append(f"离岸人民币(USD/CNH) {float(cnh_local['current_price']):g}（来源：本地行情）")
    else:
        cnh = d.get("fx_susdcnh")
        lines.append(
            f"离岸人民币(USD/CNH) {cnh[1]}（来源：新浪行情）"
            if cnh and len(cnh) > 1 and cnh[1] else "离岸人民币 暂未获取"
        )
    cny = d.get("fx_susdcny")
    lines.append(
        f"在岸人民币(USD/CNY) {cny[1]}（来源：新浪行情）"
        if cny and len(cny) > 1 and cny[1] else "在岸人民币 暂未获取"
    )
    usdx = local.get("USDX")
    if usdx and usdx.get("current_price") is not None:
        pct = usdx.get("change_pct")
        change = f" ({pct:+.2f}%)" if pct is not None else ""
        lines.append(f"美元指数 {usdx['current_price']:.2f}{change}（来源：本地行情）")
    else:
        lines.append("美元指数 暂未获取")
    return lines


def _fetch_nikkei():
    local = _local_quotes(["EWJ"], "US")
    row = local.get("EWJ")
    if row and row.get("change_pct") is not None:
        return f"日经225 {row['change_pct']:+.2f}%（来源：本地行情）"
    try:
        d = _sina_hq(["gb_ewj"])
    except Exception:
        logger.warning("晨报新浪日经兜底失败", exc_info=True)
        d = {}
    f = d.get("gb_ewj")
    return f"日经225 {f[2]}%（来源：新浪行情）" if f and f[0] else "日经225 暂未获取"


def _sina_7x24(hours: int, max_pages: int) -> list[tuple[datetime.datetime, str]]:
    """翻页抓取新浪7x24近 N 小时快讯，返回 (时间, 文本) 列表。"""
    now = datetime.datetime.now()
    since = now - datetime.timedelta(hours=hours)
    items: list[tuple[datetime.datetime, str]] = []
    for page in range(1, max_pages + 1):
        r = market_get(
            "https://zhibo.sina.com.cn/api/zhibo/feed",
            host_key="zhibo.sina.com.cn",
            params={"page": page, "page_size": 30, "zhibo_id": 152, "tag_id": 0, "dire": "f", "dpc": 1},
            headers=_ZHIBO_HEADERS, parse="json", retries=1,
            trust_env=False, log_label="晨报新浪7x24",
        )
        feed = ((r or {}).get("result") or {}).get("data", {}).get("feed", {}).get("list", [])
        if not feed:
            break
        expired = False
        for it in feed:
            t = (it.get("rich_text") or it.get("text") or "").strip()
            if not t:
                continue
            try:
                dt = datetime.datetime.strptime(it["create_time"][:19], "%Y-%m-%d %H:%M:%S")
            except (KeyError, ValueError, TypeError):
                continue
            if dt < since:
                expired = True
                break
            if dt <= now:
                items.append((dt, t))
        if expired:
            break
    return items


def _cn_now() -> datetime.datetime:
    return datetime.datetime.now(_CN_TZ).replace(tzinfo=None)


def _to_cn_naive(value) -> datetime.datetime | None:
    if not isinstance(value, datetime.datetime):
        return None
    if value.tzinfo is not None:
        return value.astimezone(_CN_TZ).replace(tzinfo=None)
    return value


def _norm_text(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", text or "")[:40]


def _local_flash_news(*, limit: int = 100, hours: int = 24) -> list[tuple[datetime.datetime, str]]:
    """本地快讯（cls/sina/eastmoney 主备），返回 (北京时间, 文本)。"""
    try:
        from src.platform.marketdata.marketdata_client import md_flash_news

        articles = md_flash_news(limit=limit) or []
    except Exception:
        logger.warning("晨报读取本地快讯失败", exc_info=True)
        return []
    since = _cn_now() - datetime.timedelta(hours=hours)
    out: list[tuple[datetime.datetime, str]] = []
    for article in articles:
        dt = _to_cn_naive(getattr(article, "publish_time", None))
        if dt is None or dt < since:
            continue
        text = (getattr(article, "content", "") or getattr(article, "title", "") or "").strip()
        if text:
            out.append((dt, text))
    return out


def _fetch_news():
    try:
        local = _local_flash_news(limit=100, hours=24)
        since = _cn_now() - datetime.timedelta(hours=24)
        need_external = not local or min(dt for dt, _ in local) > since
        external: list[tuple[datetime.datetime, str]] = []
        if need_external:
            try:
                external = _sina_7x24(hours=24, max_pages=40)
            except Exception:
                logger.warning("晨报新浪7x24兜底失败", exc_info=True)
        merged: dict[str, tuple[datetime.datetime, str]] = {}
        for dt, text in [*local, *external]:
            key = _norm_text(text)[:30]
            if key and key not in merged:
                merged[key] = (dt, text)
        items = sorted(merged.values(), key=lambda pair: pair[0], reverse=True)
        news = [f"{dt:%m-%d %H:%M} {t[:120]}" for dt, t in items[:8]]
        return news or ["近24小时暂无明显重要快讯"]
    except Exception:
        return ["国内新闻 暂未获取"]


def _fetch_margin() -> list[str]:
    """两融数据（东财沪深两市汇总，亿元），替代指数涨跌幅。"""
    from src.modules.market import margin_service

    try:
        rows = margin_service.load_rows()
    except Exception:
        logger.exception("晨报读取两融数据失败")
        rows = {}
    days = sorted(day for day, values in rows.items() if values.get("total_balance") is not None)
    if not days:
        return ["两融余额 暂未获取"]
    last_day, last = days[-1], rows[days[-1]]
    total = last["total_balance"]
    text = f"两融余额 {total:.0f} 亿（{last_day}"
    if len(days) > 1:
        previous = rows[days[-2]].get("total_balance")
        if previous:
            text += f"，较前日 {total - previous:+.0f} 亿"
    text += "，来源：东财）"
    lines = [text]
    if last.get("rz_balance") is not None:
        lines.append(f"融资余额 {last['rz_balance']:.0f} 亿")
    if last.get("rq_balance") is not None:
        lines.append(f"融券余额 {last['rq_balance']:.1f} 亿")
    return lines


def _local_market_map_stats() -> dict | None:
    try:
        from src.modules.market.api import discovery

        payload = asyncio.run(discovery.get_market_map(market="CN", limit=400))
    except Exception:
        logger.warning("晨报读取本地大盘星图失败", exc_info=True)
        return None
    stats = payload.get("stats") if isinstance(payload, dict) else None
    return stats if isinstance(stats, dict) else None


def _local_industry_boards() -> tuple[list[str], list[str]] | None:
    try:
        from src.modules.market.api import discovery
        from src.platform.persistence.database import SessionLocal

        db = SessionLocal()
        try:
            boards = asyncio.run(
                discovery.get_hot_boards(market="CN", mode="gainers", limit=12, db=db)
            )
        finally:
            db.close()
    except Exception:
        logger.warning("晨报读取本地行业板块失败", exc_info=True)
        return None
    real = [
        board
        for board in boards or []
        if board.get("name") and not str(board.get("code", "")).startswith(("CN_", "HK_", "US_"))
    ]
    if len(real) < 5:
        return None
    real.sort(
        key=lambda board: board.get("change_pct") if board.get("change_pct") is not None else -999.0,
        reverse=True,
    )
    names = [board["name"] for board in real]
    return names[:5], names[-5:]


def _fetch_a_share():
    lines = _fetch_margin()
    stats = _local_market_map_stats()
    if stats and stats.get("amount"):
        amount = float(stats["amount"]) / 1e8
        extra = ""
        if stats.get("up") is not None and stats.get("down") is not None:
            extra = f"，上涨 {stats['up']} 家/下跌 {stats['down']} 家"
        lines.append(f"两市成交额约 {amount:.0f} 亿{extra}（来源：本地行情）")
    else:
        try:
            import akshare as ak

            spot = ak.stock_zh_a_spot_em()
            amount = spot["成交额"].sum() / 1e8
            lines.append(f"两市成交额约 {amount:.0f} 亿（来源：东财）")
        except Exception:
            try:
                import akshare as ak

                spot = ak.stock_zh_a_spot()
                amount = spot["成交额"].sum() / 1e8
                lines.append(f"两市成交额约 {amount:.0f} 亿（来源：新浪）")
            except Exception:
                try:
                    d = _sina_hq(["s_sh000001", "s_sz399106"])
                    amount = (float(d["s_sh000001"][5]) + float(d["s_sz399106"][5])) / 1e4
                    lines.append(f"两市成交额约 {amount:.0f} 亿（来源：新浪实时）")
                except Exception:
                    lines.append("两市成交额 暂未获取")
    boards = _local_industry_boards()
    if boards:
        lines.append("领涨行业：" + "、".join(boards[0]))
        lines.append("领跌行业：" + "、".join(boards[1]))
    else:
        try:
            import akshare as ak

            board = ak.stock_board_industry_spot_em().sort_values("涨跌幅", ascending=False)
            lines.append("领涨行业：" + "、".join(board.head(5)["板块名称"]))
            lines.append("领跌行业：" + "、".join(board.tail(5)["板块名称"]))
        except Exception:
            try:
                import akshare as ak

                sec = ak.stock_sector_spot(indicator="新浪行业").sort_values("涨跌幅", ascending=False)
                lines.append("领涨行业：" + "、".join(sec.head(5)["板块"]))
                lines.append("领跌行业：" + "、".join(sec.tail(5)["板块"]))
            except Exception:
                lines.append("行业板块 暂未获取")
    return lines


def _local_articles(keywords: list[str], hours: int) -> list[tuple[datetime.datetime, object]]:
    """本地关键词新闻（东财搜索），按时间过滤、去重并倒序。"""
    try:
        from src.platform.marketdata.marketdata_client import md_news_by_keyword
    except Exception:
        return []
    since = _cn_now() - datetime.timedelta(hours=hours)
    seen: set[str] = set()
    out: list[tuple[datetime.datetime, object]] = []
    for keyword in keywords:
        try:
            articles = md_news_by_keyword(keyword) or []
        except Exception:
            logger.warning("晨报本地关键词搜索失败：%s", keyword, exc_info=True)
            continue
        for article in articles:
            dt = _to_cn_naive(getattr(article, "publish_time", None))
            if dt is None or dt < since:
                continue
            title = (getattr(article, "title", "") or "").strip()
            content = (getattr(article, "content", "") or "").strip()
            if not (title or content):
                continue
            key = _norm_text(title) or str(getattr(article, "external_id", "") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            out.append((dt, article))
    out.sort(key=lambda pair: pair[0], reverse=True)
    return out


def _keyword_news(hours: int, keywords: list[str], limit: int, max_pages: int = 20) -> list[str]:
    items = _local_articles(keywords, hours)
    if items:
        return [
            ((getattr(article, "title", "") or "").strip()
             or (getattr(article, "content", "") or "").strip())[:80]
            for _, article in items[:limit]
        ]
    return _fetch_keyword_news(hours, keywords, limit, max_pages=max_pages)


def _fetch_keyword_news(hours: int, keywords: list[str], limit: int, max_pages: int = 20) -> list[str]:
    items = _sina_7x24(hours=hours, max_pages=max_pages)
    return [t[:80] for _, t in items if any(k in t for k in keywords)][:limit]


def _fetch_coal_from_db() -> list[str]:
    """动力煤价格取自煤炭价格页维护的数据库数据（CCI5500 日度、长协价月度）。"""
    from src.modules.market import coal_ltc_service, coal_price_service
    from src.platform.persistence.database import SessionLocal

    coal: list[str] = []
    db = SessionLocal()
    try:
        try:
            prices = coal_price_service.load_price_rows(db)
        except Exception:
            logger.exception("晨报读取 CCI5500 失败")
            prices = {}
        if prices:
            days = sorted(prices)
            last_day = days[-1]
            last = prices[last_day]
            change = ""
            if len(days) >= 2 and prices[days[-2]]:
                pct = (last - prices[days[-2]]) / prices[days[-2]] * 100
                change = f"，较前值 {pct:+.2f}%"
            coal.append(f"CCI5500 动力煤 {last:.0f}元/吨（{last_day}{change}，来源：本地数据库）")
        else:
            coal.append("CCI5500 动力煤：暂未获取")

        try:
            points = coal_ltc_service.load_points(db)
        except Exception:
            logger.exception("晨报读取动力煤长协价失败")
            points = []
        if points:
            latest = points[-1]
            parts = [f"5500大卡 {latest['price_5500']:.0f}元/吨"]
            if latest["price_5000"] is not None:
                parts.append(f"5000大卡 {latest['price_5000']:.0f}元/吨")
            if latest["price_4500"] is not None:
                parts.append(f"4500大卡 {latest['price_4500']:.0f}元/吨")
            coal.append(f"长协价 {latest['month']}：" + "，".join(parts))
        else:
            coal.append("动力煤长协价：暂未获取")
    finally:
        db.close()
    return coal


_JYG_USER_URL = "https://www.jiuyangongshe.com/u/a23765b56dd844118c62571e4ed99775"
_JYG_HOST = "www.jiuyangongshe.com"
_JYG_TITLE_RE = re.compile(r'<div[^>]*class="book-title[^"]*"[^>]*>\s*<span>(.*?)</span>', re.S)
_JYG_HREF_RE = re.compile(r'href="/a/([0-9a-zA-Z]+)"')
_JYG_DATE_RE = re.compile(r'<div class="fs13-ash"[^>]*>([\d\- :]+)</div>')
_RUMOR_STOP_MARKERS = ("个股信息差", "市场段子", "段子", "公告", "盘面梳理")


def _extract_jyg_body(page: str | None) -> str:
    """从韭研公社 SSR 页面的 __NUXT__ 转义 HTML 提取「热点传闻」段正文。"""
    if not page:
        return ""
    match = re.search(r'content:"((?:[^"\\]|\\.)*)",url:', page)
    if not match:
        return ""
    raw = match.group(1)
    raw = (
        raw.replace("\\u003C", "<")
        .replace("\\u003E", ">")
        .replace("\\u002F", "/")
        .replace('\\"', '"')
    )
    raw = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw)
    text = re.sub(r"</p\s*>|<br\s*/?>", "\n", raw, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    paragraphs = [html_lib.unescape(part).strip() for part in text.splitlines()]
    paragraphs = [part for part in paragraphs if part]
    if not paragraphs:
        return ""
    start = next((i for i, part in enumerate(paragraphs) if "热点传闻" in part), None)
    if start is not None:
        picked = []
        for part in paragraphs[start + 1:]:
            if len(part) <= 12 and any(marker in part for marker in _RUMOR_STOP_MARKERS):
                break
            picked.append(part)
        if picked:
            return " ".join(picked)[:700]
    return " ".join(paragraphs[:6])[:500]


def _fetch_jiuyangongshe_rumors() -> str:
    """韭研公社「八卦猫」最新一期盘面传闻帖（72 小时内），返回摘要文本。"""
    page = market_get(
        _JYG_USER_URL,
        host_key=_JYG_HOST,
        headers=_PAGE_HEADERS,
        timeout=15,
        retries=1,
        log_label="韭研公社",
    )
    if not page:
        return ""
    titles = [re.sub(r"<[^>]+>", "", t).strip() for t in _JYG_TITLE_RE.findall(page)]
    hrefs = _JYG_HREF_RE.findall(page)
    dates = _JYG_DATE_RE.findall(page)
    now = _cn_now()
    target = None
    for i, title in enumerate(titles):
        if "传闻" not in title or i >= len(hrefs) or i >= len(dates):
            continue
        try:
            dt = datetime.datetime.strptime(dates[i].strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if dt < now - datetime.timedelta(hours=72):
            continue
        target = (dt, hrefs[i], title)
        break
    if not target:
        return ""
    dt, article_id, _ = target
    article = market_get(
        f"https://{_JYG_HOST}/a/{article_id}",
        host_key=_JYG_HOST,
        headers=_PAGE_HEADERS,
        timeout=15,
        retries=1,
        log_label="韭研小作文",
    )
    body = _extract_jyg_body(article)
    if not body:
        return ""
    return f"韭研公社·八卦猫（{dt:%m-%d}）热点传闻：{body[:600]}"


def _fetch_rumors() -> list[str]:
    """市场小作文：韭研公社盘面传闻帖 + 本地关键词新闻（小作文/市场传闻/网传，含澄清辟谣）。"""
    lines: list[str] = []
    try:
        post = _fetch_jiuyangongshe_rumors()
    except Exception:
        logger.warning("晨报读取韭研公社小作文失败", exc_info=True)
        post = ""
    if post:
        lines.append(post)
    try:
        items = _local_articles(["小作文", "市场传闻", "网传"], hours=48)
        for dt, article in items[:6]:
            title = (getattr(article, "title", "") or "").strip()
            content = (getattr(article, "content", "") or "").strip().replace("\n", " ")
            snippet = f"{title}｜{content[:60]}" if content and content not in title else title
            lines.append(f"{dt:%m-%d %H:%M} {snippet[:110]}")
    except Exception:
        logger.warning("晨报读取小作文关键词新闻失败", exc_info=True)
    return lines or ["暂未获取"]


_CHINAMINE_URL = "https://www.chinamine-safety.gov.cn/zfxxgk/fdzdgknr/tzgg/"
_INEN_COAL_SECURITY_URL = "https://coal.in-en.com/security/"
_CHINAMINE_ITEM_RE = re.compile(
    r'<li>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)<span>([\d\-]+)</span>', re.S
)
_INEN_COAL_ITEM_RE = re.compile(
    r'<h5[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?:</li>|</div>)', re.S
)


def _recent_date(date_str: str, since: datetime.date) -> bool:
    try:
        day = datetime.date.fromisoformat(date_str[:10])
    except ValueError:
        return False
    return since <= day <= datetime.date.today() + datetime.timedelta(days=1)


def _fetch_coal_safety_news(hours: int = 72, limit: int = 4) -> list[str]:
    """煤炭监管/矿难事故多渠道：矿山安监局通知公告 + 国际煤炭网安全动态 + 本地关键词新闻。"""
    lines: list[str] = []
    since_date = datetime.date.today() - datetime.timedelta(days=7)
    try:
        page = market_get(
            _CHINAMINE_URL,
            host_key="www.chinamine-safety.gov.cn",
            headers=_PAGE_HEADERS,
            timeout=12,
            retries=1,
            log_label="矿山安监局",
        )
        count = 0
        for _href, title_html, date_text in _CHINAMINE_ITEM_RE.findall(page or ""):
            if count >= 1 or not _recent_date(date_text, since_date):
                continue
            title = re.sub(r"<[^>]+>", "", title_html).strip()
            if title:
                lines.append(f"国家矿山安全监察局：{title}（{date_text}）")
                count += 1
    except Exception:
        logger.warning("晨报读取矿山安监局通知公告失败", exc_info=True)
    try:
        page = market_get(
            _INEN_COAL_SECURITY_URL,
            host_key="coal.in-en.com",
            headers=_PAGE_HEADERS,
            timeout=12,
            retries=1,
            log_label="国际煤炭网",
        )
        count = 0
        for _href, title_html, tail in _INEN_COAL_ITEM_RE.findall(page or ""):
            if count >= 1:
                break
            dm = re.search(r"<i[^>]*>([\d\-]+)</i>", tail)
            if not dm or not _recent_date(dm.group(1), since_date):
                continue
            title = re.sub(r"<[^>]+>", "", title_html).strip()
            if not title:
                continue
            sm = re.search(r"来源[：:]\s*([^<]+)", tail)
            source = sm.group(1).strip() if sm else "国际煤炭网"
            lines.append(f"{source}：{title}（{dm.group(1)}）")
            count += 1
    except Exception:
        logger.warning("晨报读取国际煤炭网安全动态失败", exc_info=True)
    try:
        raw_hits = _keyword_news(
            hours, ["煤矿事故", "矿难", "国家矿山安全监察局", "煤矿安全", "煤监局"], limit * 3
        )
        safety_terms = ("矿难", "煤矿", "矿山", "煤监", "安监", "事故", "瞒报", "安全监管", "约谈", "通报")
        lines.extend([hit for hit in raw_hits if any(term in hit for term in safety_terms)])
    except Exception:
        logger.warning("晨报煤炭安全关键词新闻失败", exc_info=True)
    seen: set[str] = set()
    result: list[str] = []
    for line in lines:
        key = _norm_text(line)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(line)
    return result[:limit]


def _hog_third_party_mentions(hours: int = 168, limit: int = 2) -> list[str]:
    """近 7 天提及涌益咨询/卓创资讯等第三方能繁母猪口径的本地新闻。"""
    try:
        from src.platform.marketdata.marketdata_client import md_news_by_keyword

        articles = md_news_by_keyword("能繁母猪") or []
    except Exception:
        logger.warning("晨报读取能繁母猪第三方口径新闻失败", exc_info=True)
        return []
    since = _cn_now() - datetime.timedelta(hours=hours)
    seen: set[str] = set()
    rows: list[tuple[datetime.datetime, str]] = []
    for article in articles:
        dt = _to_cn_naive(getattr(article, "publish_time", None))
        if dt is None or dt < since:
            continue
        title = (getattr(article, "title", "") or "").strip()
        content = (getattr(article, "content", "") or "").strip()
        text = f"{title} {content}"
        if not any(name in text for name in ("涌益", "卓创")):
            continue
        key = _norm_text(title)
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append((dt, title))
    rows.sort(key=lambda pair: pair[0], reverse=True)
    return [f"第三方口径动态：{dt:%m-%d} {title[:64]}" for dt, title in rows[:limit]]


def _fetch_hog() -> list[str]:
    """生猪产业跟踪：中国养猪网日度价格与猪粮比 + 农业农村部月度存栏。"""
    from src.modules.market import hog_cycle_service

    lines: list[str] = []
    payload: dict = {}
    try:
        payload = hog_cycle_service.get_curve_payload(hog_cycle_service.HOG_CYCLE_GROUP_ID, 30)
    except Exception:
        logger.exception("晨报读取生猪周期数据失败")
    daily = payload.get("daily") or {}
    days = daily.get("dates") or []
    pigs = daily.get("hog_price") or []
    if days and pigs:
        change = ""
        if len(pigs) > 1 and pigs[-2]:
            change = f"，较前日 {(pigs[-1] - pigs[-2]) / pigs[-2] * 100:+.2f}%"
        lines.append(f"外三元生猪 {pigs[-1]:.2f} 元/公斤（{days[-1]}{change}，来源：中国养猪网）")
    else:
        lines.append("生猪价格 暂未获取")
    ratios = daily.get("ratio") or []
    if ratios:
        level = hog_cycle_service.ratio_level(ratios[-1])
        lines.append(f"猪粮比 {ratios[-1]:.2f}:1" + (f"（{level}）" if level else ""))
    metrics = {metric.get("id"): metric for metric in payload.get("metrics") or []}
    sow = metrics.get("sow")
    if sow:
        lines.append(
            f"能繁母猪存栏 {sow['latest']:.0f} 万头（{str(sow.get('latest_date') or '')[:7]}，来源：农业农村部）"
        )
    third = payload.get("third_party") or {}
    if isinstance(third, dict) and third.get("total") is not None and third.get("month"):
        details = [str(third["month"])]
        if third.get("mom_pct") is not None:
            details.append(f"环比 {float(third['mom_pct']):+.2f}%")
        if third.get("yoy_pct") is not None:
            details.append(f"同比 {float(third['yoy_pct']):+.2f}%")
        lines.append(
            f"能繁母猪（钢联样本）{float(third['total']):.1f} 万头（{'，'.join(details)}，来源：上海钢联）"
        )
    try:
        lines.extend(_hog_third_party_mentions())
    except Exception:
        logger.warning("晨报读取能繁母猪第三方口径动态失败", exc_info=True)
    try:
        hits = _keyword_news(72, ["生猪", "猪价", "能繁母猪", "猪肉", "收储", "养殖"], 2)
        lines.append("生猪行业动态：" + "；".join(hits) if hits else "生猪行业动态：近72小时暂无重大政策变化")
    except Exception:
        lines.append("生猪行业动态：暂未获取")
    return lines


def _fetch_aluminum_inventory() -> list[str]:
    """电解铝社会库存取自统计数据「铝锭库存」分组（Mysteel）。"""
    from src.modules.market import aluminum_inventory_service
    from src.platform.persistence.database import SessionLocal

    db = SessionLocal()
    try:
        payload = aluminum_inventory_service.get_curve_payload(
            db, aluminum_inventory_service.ALUMINUM_INVENTORY_GROUP_ID, 30
        )
    except Exception:
        logger.exception("晨报读取铝锭库存失败")
        return ["社会库存 暂未获取"]
    finally:
        db.close()
    metrics = {metric.get("id"): metric for metric in payload.get("metrics") or []}
    social = metrics.get("social")
    if not social:
        return ["社会库存 暂未获取"]
    change = ""
    if social.get("delta") is not None:
        change = f"，较上期 {social['delta']:+.1f} 万吨"
    return [
        f"社会库存 {social['latest']:.1f} 万吨"
        f"（{social.get('latest_date') or '暂未获取'}{change}，来源：Mysteel）"
    ]


def _fetch_commodity_industry():
    coal, alu = _fetch_coal_from_db(), []
    # 矿难与行业政策 — 矿山安监局/国际煤炭网/本地关键词新闻多渠道
    try:
        hits = _fetch_coal_safety_news(hours=72, limit=4)
        coal.append("煤炭行业动态：" + "；".join(hits) if hits else "煤炭行业动态：近48小时暂无重大矿难或政策变化")
    except Exception:
        coal.append("煤炭行业动态：暂未获取")
    # 电解铝 — 沪铝主力价格（本地优先）
    al0 = next((q for q in _local_commodities() if q.get("symbol") == "AL0"), None)
    if al0 and al0.get("current_price") is not None:
        pct = al0.get("change_pct")
        change = f" ({pct:+.2f}%)" if pct is not None else ""
        alu.append(f"沪铝主力 {float(al0['current_price']):g}{change}")
    else:
        try:
            d = _sina_hq(["nf_AL0"])
            f = d.get("nf_AL0")
            if f:
                pct = (float(f[7]) - float(f[4])) / float(f[4]) * 100 if f[7] and f[4] else 0
                alu.append(f"沪铝主力 {f[7]} ({pct:+.2f}%)")
            else:
                alu.append("沪铝：暂未获取")
        except Exception:
            alu.append("沪铝：暂未获取")
    alu.extend(_fetch_aluminum_inventory())
    # 铝行业监管风向 — 本地关键词新闻
    try:
        hits = _keyword_news(72, ["电解铝", "铝", "铝价", "铝业", "氧化铝", "有色行业", "有色金属"], 2)
        alu.append("铝行业动态：" + "；".join(hits) if hits else "铝行业动态：近72小时暂无重大政策变化")
    except Exception:
        alu.append("铝行业动态：暂未获取")
    return coal, alu, _fetch_hog()


def _refresh_statistics() -> dict:
    """发送晨报前强制刷新全部统计数据分组，失败项只记录不阻断。"""
    from src.modules.market import statistics_refresh
    from src.platform.persistence.database import SessionLocal

    db = SessionLocal()
    try:
        summary = statistics_refresh.refresh_all(db)
    except Exception:
        logger.exception("晨报刷新统计数据失败")
        return {}
    finally:
        db.close()
    logger.info(
        "[晨报] 统计数据已刷新：%s/%s 组，耗时 %ss，失败 %s",
        len(summary["refreshed"]),
        summary["total"],
        summary["duration_s"],
        summary["failed"] or "无",
    )
    return summary


class MorningReportAgent(BaseAgent):
    """每日晨报 Agent（全市场盘前晨报，Bark 直连推送）"""

    name = "morning_report"
    display_name = "每日晨报"
    description = "盘前抓取隔夜全球市场、快讯与煤炭/电解铝/生猪产业动态，AI 生成晨报并推送 Bark"

    async def collect(self, context: AgentContext) -> dict:
        if not is_trading_day("CN"):
            return {"skipped": True, "reason": "今日非 A 股交易日"}
        refresh = await asyncio.to_thread(_refresh_statistics)
        (us, tech, cn), comm, fx, nikkei, news, ashare, (coal, alu, hog), rumors = await asyncio.gather(
            asyncio.to_thread(_fetch_us_market),
            asyncio.to_thread(_fetch_commodities),
            asyncio.to_thread(_fetch_fx),
            asyncio.to_thread(_fetch_nikkei),
            asyncio.to_thread(_fetch_news),
            asyncio.to_thread(_fetch_a_share),
            asyncio.to_thread(_fetch_commodity_industry),
            asyncio.to_thread(_fetch_rumors),
        )
        return {
            "us": us, "tech": tech, "cn": cn, "comm": comm, "fx": fx,
            "nikkei": nikkei, "news": news, "ashare": ashare, "coal": coal, "alu": alu, "hog": hog,
            "rumors": rumors,
            "statistics_refresh": refresh,
            "timestamp": datetime.datetime.now().isoformat(),
        }

    def build_prompt(self, data: dict, context: AgentContext) -> tuple[str, str]:
        system_prompt = SYSTEM_PROMPT
        user_content = "\n".join([
            "== 隔夜美股（本地行情优先，缺失回退新浪）==", *data["us"],
            "重点科技股：" + "；".join(data["tech"]),
            "中概股：" + "；".join(data["cn"]),
            "== 商品（纽约黄金/纽约原油/美铜/伦敦金现货）== " + "；".join(data["comm"]),
            "== 汇率 ==", *data["fx"],
            "== 亚太早盘 ==", data["nikkei"],
            "== 国内快讯（本地快讯优先，近24h）==", *data["news"],
            "== A股昨日复盘 ==", *data["ashare"],
            "== 动力煤 ==", *data["coal"],
            "== 电解铝 ==", *data["alu"],
            "== 生猪 ==", *data["hog"],
            "== 市场小作文（未经证实传闻，仅供情绪参考）==", *data.get("rumors", []),
        ])
        return system_prompt, "真实数据如下：\n" + user_content

    async def analyze(self, context: AgentContext, data: dict) -> AnalysisResult:
        if data.get("skipped"):
            return AnalysisResult(
                agent_name=self.name,
                title=f"【{self.display_name}】{datetime.date.today():%m月%d日}",
                content="今日非 A 股交易日，晨报跳过。",
                raw_data={"skipped": True},
            )
        system_prompt, user_content = self.build_prompt(data, context)
        system_prompt = self.apply_report_language(context, system_prompt)
        report = (await context.ai_client.chat(system_prompt, user_content)).strip()
        if "\n\n" in report:
            subtitle, body = report.split("\n\n", 1)
        else:
            subtitle, body = "", report
        today = datetime.date.today()
        weekday = "一二三四五六日"[today.weekday()]
        title = f"【A股晨报】{today:%m月%d日} 星期{weekday}"
        result = AnalysisResult(
            agent_name=self.name,
            title=title,
            content=report,
            notify_content=body,
            raw_data={**data, "subtitle": subtitle},
        )
        await asyncio.to_thread(
            save_analysis,
            agent_name=self.name,
            stock_symbol="*",
            content=report,
            title=title,
            raw_data={
                "timestamp": data.get("timestamp"),
                "subtitle": subtitle,
                "prompt_context": user_content[:12000],
            },
        )
        return result

    async def should_notify(self, result: AnalysisResult) -> bool:
        return not result.raw_data.get("skipped")

    async def send_notification(self, context: AgentContext, result: AnalysisResult) -> dict:
        channel = await asyncio.to_thread(resolve_bark_channel, self.name)
        if channel is None:
            return {"success": False, "skipped": "no_bark_channel"}
        page_url = ""
        body = result.notify_content or result.content
        if not result.raw_data.get("skipped"):
            page_url = await asyncio.to_thread(
                morning_page.create_morning_page,
                title=result.title,
                content=body,
                subtitle=result.raw_data.get("subtitle", ""),
            )
            if not page_url:
                logger.warning("未配置 panwatch_base_url，晨报以纯文本推送")
            else:
                # 通知中心与 Bark 保持同一形态：展示摘要副标题与报告页链接
                result.raw_data["report_url"] = page_url
        config = channel.config or {}
        extra = {"url": page_url} if page_url else {}
        return await bark.send(
            config.get("device_key", ""),
            result.title,
            "查看报告：%s" % page_url if page_url else body,
            server=(config.get("server_url") or "").strip() or bark.DEFAULT_SERVER,
            subtitle=result.raw_data.get("subtitle", ""),
            group="晨报",
            **extra,
        )