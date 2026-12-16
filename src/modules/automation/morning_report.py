"""每日晨报 Agent — 移植自 share/task/daily_report_push.py。

盘前抓取隔夜全球市场数据 → AI 按晨报模板生成 → 生成 PanWatch 公开报告页
→ Bark 推送报告链接（分组「晨报」，副标题为一句话提要）；未配置公开地址时回退纯文本。
数据源：新浪行情、新浪财经7x24、东财（两融）、CCTD、akshare（A股复盘/库存）、中国养猪网/农业农村部（生猪）。
无法获取的项按模板标注「暂未获取」，禁止编造。
"""

import asyncio
import datetime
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
· 生猪：外三元猪价与猪粮比、能繁母猪存栏、收储/产能政策动向

**五、今日关注与策略**
（一两段预判和细分板块提示，结合动力煤、电解铝、生猪产业动态）

以上内容由AI生成，仅供参考，不构成投资建议

5. 正文控制在900字以内；除第五部分用连贯段落外，每个要点必须写成「· 主题：内容」，主题控制在 2~8 个字（如「· 美股：三大指数…」），便于程序转成「主题/内容」两列表格。"""

_SINA_HEADERS = {"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}
_ZHIBO_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/7x24/"}

US_INDICES = [("gb_dia", "道琼斯"), ("gb_qqq", "纳斯达克100"), ("gb_spy", "标普500")]
US_TECHS = [("gb_nvda", "英伟达"), ("gb_aapl", "苹果"), ("gb_msft", "微软"),
            ("gb_tsla", "特斯拉"), ("gb_googl", "谷歌"), ("gb_amd", "AMD"),
            ("gb_ant", "Anthropic")]
CN_STOCKS = [("gb_baba", "阿里巴巴"), ("gb_pdd", "拼多多"), ("gb_jd", "京东"), ("gb_ntes", "网易")]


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


def _fetch_us_market():
    d = _sina_hq([c for c, _ in US_INDICES] + [c for c, _ in US_TECHS] + [c for c, _ in CN_STOCKS])
    lines = []
    for code, name in US_INDICES:
        f = d.get(code)
        lines.append(f"{name} {f[2]}%（来源：新浪行情）" if f and f[0] else f"{name} 暂未获取")
    tech = []
    for code, name in US_TECHS:
        f = d.get(code)
        tech.append(f"{name} {f[1]} ({f[2]}%)" if f and f[0] else f"{name} 暂未获取")
    cns = []
    for code, name in CN_STOCKS:
        f = d.get(code)
        cns.append(f"{name} {f[1]} ({f[2]}%)" if f and f[0] else f"{name} 暂未获取")
    return lines, tech, cns


def _fetch_commodities():
    d = _sina_hq(["hf_GC", "hf_CL", "hf_HG", "hf_XAU"])
    lines = []
    for code in ["hf_GC", "hf_CL", "hf_HG", "hf_XAU"]:
        f = d.get(code)
        if f and f[0]:
            try:
                pct = (float(f[0]) - float(f[7])) / float(f[7]) * 100
            except (ValueError, ZeroDivisionError):
                pct = float("nan")
            lines.append(f"{f[13]} {f[0]} ({pct:+.2f}%)" if pct == pct else f"{f[13]} {f[0]}")
        else:
            lines.append("暂未获取")
    return lines  # 纽约黄金 / 纽约原油 / 美铜 / 伦敦金现货


def _fetch_fx():
    d = _sina_hq(["fx_susdcnh", "fx_susdcny"])
    lines = []
    cnh, cny = d.get("fx_susdcnh"), d.get("fx_susdcny")
    lines.append(f"离岸人民币(USD/CNH) {cnh[1]}（来源：新浪行情）" if cnh and cnh[1] else "离岸人民币 暂未获取")
    lines.append(f"在岸人民币(USD/CNY) {cny[1]}（来源：新浪行情）" if cny and cny[1] else "在岸人民币 暂未获取")
    try:
        from src.modules.market.api import market as market_api

        quotes = market_api.build_commodities()
        usdx = next((q for q in quotes if q.get("symbol") == "USDX"), None)
    except Exception:
        logger.exception("晨报读取美元指数失败")
        usdx = None
    if usdx and usdx.get("current_price") is not None:
        pct = usdx.get("change_pct")
        change = f" ({pct:+.2f}%)" if pct is not None else ""
        lines.append(f"美元指数 {usdx['current_price']:.2f}{change}（来源：新浪行情）")
    else:
        lines.append("美元指数 暂未获取")
    return lines


def _fetch_nikkei():
    d = _sina_hq(["gb_ewj"])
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


def _fetch_news():
    try:
        items = _sina_7x24(hours=24, max_pages=40)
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


def _fetch_a_share():
    import akshare as ak
    lines = _fetch_margin()
    try:
        spot = ak.stock_zh_a_spot_em()
        amount = spot["成交额"].sum() / 1e8
        lines.append(f"两市成交额约 {amount:.0f} 亿（来源：东财）")
    except Exception:
        try:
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
    try:
        board = ak.stock_board_industry_spot_em().sort_values("涨跌幅", ascending=False)
        lines.append("领涨行业：" + "、".join(board.head(5)["板块名称"]))
        lines.append("领跌行业：" + "、".join(board.tail(5)["板块名称"]))
    except Exception:
        try:
            sec = ak.stock_sector_spot(indicator="新浪行业").sort_values("涨跌幅", ascending=False)
            lines.append("领涨行业：" + "、".join(sec.head(5)["板块"]))
            lines.append("领跌行业：" + "、".join(sec.tail(5)["板块"]))
        except Exception:
            lines.append("行业板块 暂未获取")
    return lines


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
    try:
        hits = _fetch_keyword_news(72, ["生猪", "猪价", "能繁母猪", "猪肉", "收储", "养殖"], 2)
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
    # 矿难与行业政策 — 从新闻快讯搜关键词
    try:
        hits = _fetch_keyword_news(48, ["矿难", "煤矿事故", "煤炭", "动力煤", "煤价", "安监", "煤炭行业政策"], 3)
        coal.append("煤炭行业动态：" + "；".join(hits) if hits else "煤炭行业动态：近48小时暂无重大矿难或政策变化")
    except Exception:
        coal.append("煤炭行业动态：暂未获取")
    # 电解铝 — 沪铝主力价格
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
    # 铝行业监管风向 — 搜新闻
    try:
        hits = _fetch_keyword_news(72, ["电解铝", "铝", "铝价", "铝业", "氧化铝", "有色行业", "有色金属"], 2)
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
        (us, tech, cn), comm, fx, nikkei, news, ashare, (coal, alu, hog) = await asyncio.gather(
            asyncio.to_thread(_fetch_us_market),
            asyncio.to_thread(_fetch_commodities),
            asyncio.to_thread(_fetch_fx),
            asyncio.to_thread(_fetch_nikkei),
            asyncio.to_thread(_fetch_news),
            asyncio.to_thread(_fetch_a_share),
            asyncio.to_thread(_fetch_commodity_industry),
        )
        return {
            "us": us, "tech": tech, "cn": cn, "comm": comm, "fx": fx,
            "nikkei": nikkei, "news": news, "ashare": ashare, "coal": coal, "alu": alu, "hog": hog,
            "statistics_refresh": refresh,
            "timestamp": datetime.datetime.now().isoformat(),
        }

    def build_prompt(self, data: dict, context: AgentContext) -> tuple[str, str]:
        system_prompt = SYSTEM_PROMPT
        user_content = "\n".join([
            "== 隔夜美股（新浪行情）==", *data["us"],
            "重点科技股：" + "；".join(data["tech"]),
            "中概股：" + "；".join(data["cn"]),
            "== 商品（新浪行情）== 纽约黄金/纽约原油/美铜/伦敦金现货：" + "；".join(data["comm"]),
            "== 汇率 ==", *data["fx"],
            "== 亚太早盘 ==", data["nikkei"],
            "== 国内快讯（新浪7x24，近24h）==", *data["news"],
            "== A股昨日复盘 ==", *data["ashare"],
            "== 动力煤 ==", *data["coal"],
            "== 电解铝 ==", *data["alu"],
            "== 生猪 ==", *data["hog"],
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