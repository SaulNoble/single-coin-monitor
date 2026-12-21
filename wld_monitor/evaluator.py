"""Alert evaluation and Bark message formatting."""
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


def format_alert_message(
    snapshot: PriceSnapshot,
    window_minutes: int,
    threshold_pct: float,
    now_dt: datetime | None = None,
) -> tuple[str, str]:
    dt = now_dt or datetime.now()
    base_coin = snapshot.symbol.removesuffix("USDT")
    title = f"🚀 {base_coin} {window_minutes}分钟上涨 +{snapshot.change_pct:.2f}%"
    body = (
        f"币种: {snapshot.symbol} (币安永续)\n"
        f"现价: {snapshot.current_price:.4f} USDT\n"
        f"{window_minutes}m基准: {snapshot.ref_price:.4f} USDT\n"
        f"涨幅: +{snapshot.change_pct:.2f}% (阈值 +{threshold_pct:.2f}%)\n"
        f"时间: {dt.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    return title, body
