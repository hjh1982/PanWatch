"""K 线形态识别（螺旋桨）测试。

覆盖:
1. _detect_kline_pattern 对「小实体 + 对称长上下影 + 振幅超过 ATR」判为螺旋桨
2. 振幅不足 / 影线不对称时不应误判
3. get_technical_indicators 将形态写入 kline_pattern 字段
"""

from __future__ import annotations

from src.platform.marketdata.collectors.kline_collector import (
    KlineCollector,
    KlineData,
    _detect_kline_pattern,
    _match_kline_patterns,
    detect_spinning_tops,
)


def _mk(o: float, h: float, l: float, c: float, day: int = 0) -> KlineData:
    return KlineData(date=f"2026-06-{day:02d}", open=o, high=h, low=l, close=c, volume=1000)


def _history(atr_range: float, n: int = 15) -> list[KlineData]:
    """构造 n 根振幅恒为 atr_range 的 K 线，使前 14 日 ATR == atr_range。"""
    half = atr_range / 2
    return [_mk(10, 10 + half, 10 - half, 10, day=i + 1) for i in range(n)]


def test_spinning_top_detected() -> None:
    """实体占比 15%、上下影对称且振幅 > 1.2×ATR -> 螺旋桨。"""
    # 前 15 根振幅 2.0，ATR=2.0；当前振幅 3.3 >= 2.4
    klines = _history(2.0) + [_mk(10, 11.8, 8.5, 10.5, day=20)]
    assert _detect_kline_pattern(klines) == "螺旋桨"


def test_spinning_top_rejected_when_range_below_atr() -> None:
    """形状像螺旋桨但振幅不足 1.2×ATR（横盘小波动）-> 不判为螺旋桨。"""
    klines = _history(4.0) + [_mk(10, 11.8, 8.5, 10.5, day=20)]
    assert _detect_kline_pattern(klines) != "螺旋桨"


def test_spinning_top_rejected_when_shadows_asymmetric() -> None:
    """上影过短、下影过长 -> 不判为螺旋桨。"""
    klines = _history(2.0) + [_mk(10, 10.4, 8.0, 10.3, day=20)]
    assert _detect_kline_pattern(klines) != "螺旋桨"


def test_doji_still_takes_precedence() -> None:
    """实体极小的十字星不应被螺旋桨覆盖。"""
    klines = _history(2.0) + [_mk(10, 11.5, 8.5, 10.05, day=20)]
    assert _detect_kline_pattern(klines) == "十字星"


def test_match_kline_patterns_allows_doji_spinning_top_overlap() -> None:
    """多标签匹配：对称长影的十字星同时也是螺旋桨，单标签接口仍取第一个。"""
    klines = _history(2.0) + [_mk(10, 11.5, 8.5, 10.05, day=20)]
    matched = _match_kline_patterns(klines)
    assert matched == ["十字星", "螺旋桨"]
    assert _detect_kline_pattern(klines) == matched[0]


def test_match_kline_patterns_returns_engulfing_and_big_candle() -> None:
    """同一根K线同时命中看涨吞没与大阳线，按优先级顺序返回。"""
    klines = _history(2.0) + [
        _mk(10.0, 10.5, 8.9, 9.0, day=19),
        _mk(8.95, 11.0, 8.9, 10.8, day=20),
    ]
    assert _match_kline_patterns(klines) == ["看涨吞没", "大阳线"]


def test_large_body_not_spinning_top() -> None:
    """大实体 K 线不判为螺旋桨。"""
    klines = _history(2.0) + [_mk(10, 11.2, 9.9, 11.0, day=20)]
    assert _detect_kline_pattern(klines) != "螺旋桨"


def test_detect_spinning_tops_marks_only_pattern_bar() -> None:
    """逐根标记 — 历史十字星不误标，最后一根螺旋桨标 True。"""
    klines = _history(2.0) + [_mk(10, 11.8, 8.5, 10.5, day=20)]
    flags = detect_spinning_tops(klines)
    assert flags == [False] * (len(klines) - 1) + [True]


def test_serialize_klines_includes_spinning_top_flag() -> None:
    """K 线接口序列化 — 每根 K 线带 spinning_top 布尔字段。"""
    from src.modules.market.api.klines import _serialize_klines

    klines = _history(2.0) + [_mk(10, 11.8, 8.5, 10.5, day=20)]
    rows = _serialize_klines(klines)
    assert len(rows) == len(klines)
    assert rows[-1]["spinning_top"] is True
    assert all(row["spinning_top"] is False for row in rows[:-1])


def test_technical_indicators_expose_spinning_top() -> None:
    """get_technical_indicators 将螺旋桨写入 kline_pattern 字段。"""
    from src.platform.marketdata.models import MarketCode

    class MarketStub:
        value = MarketCode.CN

    klines = _history(2.0) + [_mk(10, 11.8, 8.5, 10.5, day=20)]
    ind = KlineCollector(MarketStub()).get_technical_indicators(klines=klines)
    assert ind.kline_pattern == "螺旋桨"
