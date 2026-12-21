"""Alert evaluation (rise & mandatory drop rules) and message formatting."""
from __future__ import annotations

from datetime import datetime

from wld_monitor.market import PriceSnapshot


def should_alert(
    snapshot: PriceSnapshot,
    threshold_pct: float,
    last_alert_ts: float,
    cooldown_seconds: int,
    now_ts: float,
) -> bool:
    if snapshot.change_pct < threshold_pct:
        return False
    if last_alert_ts > 0 and (now_ts - last_alert_ts) < cooldown_seconds:
        return False
    return True


def should_alert_drop(
    snapshot: PriceSnapshot,
    drop_threshold_pct: float,
    last_alert_ts: float,
    cooldown_seconds: int,
    now_ts: float,
) -> bool:
    if snapshot.change_pct > -abs(drop_threshold_pct):
        return False
    if last_alert_ts > 0 and (now_ts - last_alert_ts) < cooldown_seconds:
        return False
    return True


def should_alert_bull5m(
    green_count: int,
    total_bars: int,
    lookback: int,
    min_green: int,
    last_alert_ts: float,
    cooldown_seconds: int,
    now_ts: float,
) -> bool:
    if total_bars < lookback or green_count < min_green:
        return False
    if last_alert_ts > 0 and (now_ts - last_alert_ts) < cooldown_seconds:
        return False
    return True


def format_bull5m_alert_message(
    snapshot: PriceSnapshot,
    green_count: int,
    lookback: int,
    min_green: int,
    now_dt: datetime | None = None,
) -> tuple[str, str]:
    dt = now_dt or datetime.now()
    base_coin = snapshot.symbol.removesuffix("USDT")
    title = f"📈 {base_coin} 近{lookback}根5m K线出现{green_count}根阳线"
    body = (
        f"币种: {snapshot.symbol} ({snapshot.source})\n"
        f"现价: {snapshot.current_price:.4f} USDT\n"
        f"阳线数: {green_count}/{lookback} 根 (阈值 ≥ {min_green} 根)\n"
        f"时间: {dt.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    return title, body


def format_alert_message(
    snapshot: PriceSnapshot,
    window_minutes: int,
    threshold_pct: float,
    now_dt: datetime | None = None,
    direction: str = "up",
) -> tuple[str, str]:
    dt = now_dt or datetime.now()
    base_coin = snapshot.symbol.removesuffix("USDT")
    win_label = "1小时" if window_minutes == 60 else f"{window_minutes}分钟"
    if direction == "down":
        title = f"🔻 {base_coin} {win_label}下跌 {snapshot.change_pct:.2f}%"
        cond_line = f"跌幅: {snapshot.change_pct:.2f}% (阈值 -{abs(threshold_pct):.2f}%)"
    else:
        title = f"🚀 {base_coin} {win_label}上涨 +{snapshot.change_pct:.2f}%"
        cond_line = f"涨幅: +{snapshot.change_pct:.2f}% (阈值 +{threshold_pct:.2f}%)"
    body = (
        f"币种: {snapshot.symbol} ({snapshot.source})\n"
        f"现价: {snapshot.current_price:.4f} USDT\n"
        f"{win_label}基准: {snapshot.ref_price:.4f} USDT\n"
        f"{cond_line}\n"
        f"时间: {dt.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    return title, body
