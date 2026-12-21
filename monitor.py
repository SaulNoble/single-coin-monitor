"""24h WLDUSDT 5-minute surge monitor daemon."""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from wld_monitor.config import MonitorConfig, load_config, load_json, save_json_atomic
from wld_monitor.evaluator import (
    format_alert_message,
    format_bull5m_alert_message,
    should_alert,
    should_alert_bull5m,
    should_alert_drop,
)
from wld_monitor.market import (
    compute_window_snapshot,
    count_recent_green_5m,
    fetch_klines_with_failover,
)
from wld_monitor.notifier import play_alarm_sound, send_bark

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
STATE_DIR = ROOT / "state"
LOG_DIR = ROOT / "logs"
STATUS_PATH = STATE_DIR / "status.json"
ALERT_STATE_PATH = STATE_DIR / "alert_state.json"
PID_PATH = STATE_DIR / "monitor.pid"

STOP = False


def _handle_signal(_signum, _frame) -> None:
    global STOP
    STOP = True


def setup_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("wld_monitor")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        fh = RotatingFileHandler(
            LOG_DIR / "wld_monitor.log",
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
        if sys.stdout is not None:
            sh = logging.StreamHandler(sys.stdout)
            sh.setFormatter(fmt)
            logger.addHandler(sh)
    return logger


def run_poll_once(cfg: MonitorConfig, logger: logging.Logger) -> dict:
    now_ts = time.time()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    alert_state = load_json(ALERT_STATE_PATH, {"last_alert_ts": 0.0, "alert_count": 0})
    last_alert_ts = float(alert_state.get("last_alert_ts", 0.0))
    alert_count = int(alert_state.get("alert_count", 0))

    max_window = max(65, cfg.window_minutes, cfg.window15_minutes, cfg.bull5m_lookback * 5 + 10)
    source, candles = fetch_klines_with_failover(
        cfg.api_base, cfg.symbol, max_window, cfg.timeout_seconds
    )
    now_ms = int(now_ts * 1000)
    snap = compute_window_snapshot(
        cfg.symbol, candles, cfg.window_minutes, now_ms, source=source
    )
    snap15 = compute_window_snapshot(
        cfg.symbol, candles, cfg.window15_minutes, now_ms, source=source
    )
    snap60 = compute_window_snapshot(
        cfg.symbol, candles, 60, now_ms, source=source
    )
    green_5m, total_5m = count_recent_green_5m(candles, cfg.bull5m_lookback, now_ms)
    alerted = False

    hit_up_5m = should_alert(snap, cfg.threshold_pct, last_alert_ts, cfg.cooldown_seconds, now_ts)
    hit_up_15m = should_alert(
        snap15, cfg.window15_threshold_pct, last_alert_ts, cfg.cooldown_seconds, now_ts
    )
    hit_dn_5m = should_alert_drop(snap, cfg.drop5_threshold_pct, last_alert_ts, cfg.cooldown_seconds, now_ts)
    hit_dn_15m = should_alert_drop(snap15, cfg.drop15_threshold_pct, last_alert_ts, cfg.cooldown_seconds, now_ts)
    hit_dn_60m = should_alert_drop(snap60, cfg.drop60_threshold_pct, last_alert_ts, cfg.cooldown_seconds, now_ts)
    hit_bull_5m = should_alert_bull5m(
        green_5m, total_5m, cfg.bull5m_lookback, cfg.bull5m_min_green, last_alert_ts, cfg.cooldown_seconds, now_ts
    )

    if hit_up_5m or hit_up_15m or hit_dn_5m or hit_dn_15m or hit_dn_60m or hit_bull_5m:
        play_alarm_sound()
        if hit_up_5m:
            title, body = format_alert_message(snap, cfg.window_minutes, cfg.threshold_pct, direction="up")
            hit_chg = snap.change_pct
        elif hit_up_15m:
            title, body = format_alert_message(snap15, cfg.window15_minutes, cfg.window15_threshold_pct, direction="up")
            hit_chg = snap15.change_pct
        elif hit_dn_5m:
            title, body = format_alert_message(snap, cfg.window_minutes, cfg.drop5_threshold_pct, direction="down")
            hit_chg = snap.change_pct
        elif hit_dn_15m:
            title, body = format_alert_message(snap15, cfg.window15_minutes, cfg.drop15_threshold_pct, direction="down")
            hit_chg = snap15.change_pct
        elif hit_dn_60m:
            title, body = format_alert_message(snap60, 60, cfg.drop60_threshold_pct, direction="down")
            hit_chg = snap60.change_pct
        else:
            title, body = format_bull5m_alert_message(snap, green_5m, cfg.bull5m_lookback, cfg.bull5m_min_green)
            hit_chg = snap.change_pct
        body += f"\n5m: {snap.change_pct:+.2f}% | 15m: {snap15.change_pct:+.2f}% | 1h: {snap60.change_pct:+.2f}% | 10x5m阳线: {green_5m}/{total_5m}"
        resp = send_bark(cfg.bark, title, body) if cfg.bark.enabled else {"skipped": "bark_disabled"}
        alerted = True
        last_alert_ts = now_ts
        alert_count += 1
        save_json_atomic(
            ALERT_STATE_PATH,
            {
                "last_alert_ts": last_alert_ts,
                "last_alert_at": now_str,
                "last_alert_change_pct": round(hit_chg, 4),
                "alert_count": alert_count,
            },
        )
        logger.info("ALERT SENT: %s | resp=%s", title, resp)

    status = {
        "pid": os.getpid(),
        "updated_at": now_str,
        "symbol": snap.symbol,
        "source": snap.source,
        "price": snap.current_price,
        "ref_price": snap.ref_price,
        "window_minutes": cfg.window_minutes,
        "change_pct": round(snap.change_pct, 4),
        "threshold_pct": cfg.threshold_pct,
        "change15_pct": round(snap15.change_pct, 4),
        "threshold15_pct": cfg.window15_threshold_pct,
        "change60_pct": round(snap60.change_pct, 4),
        "drop5_threshold_pct": cfg.drop5_threshold_pct,
        "drop15_threshold_pct": cfg.drop15_threshold_pct,
        "drop60_threshold_pct": cfg.drop60_threshold_pct,
        "green5m_count": green_5m,
        "bull5m_lookback": cfg.bull5m_lookback,
        "bull5m_min_green": cfg.bull5m_min_green,
        "cooldown_seconds": cfg.cooldown_seconds,
        "last_alert_at": alert_state.get("last_alert_at", "") if not alerted else now_str,
        "alert_count": alert_count,
        "last_error": "",
    }
    save_json_atomic(STATUS_PATH, status)
    return status


def main() -> int:
    parser = argparse.ArgumentParser(description="WLDUSDT 24h Bark monitor")
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--once", action="store_true", help="Run a single poll and exit")
    parser.add_argument("--test-bark", action="store_true", help="Send a test Bark push")
    args = parser.parse_args()

    logger = setup_logger()
    cfg = load_config(Path(args.config))

    if args.test_bark:
        source, candles = fetch_klines_with_failover(
            cfg.api_base, cfg.symbol, cfg.window_minutes, cfg.timeout_seconds
        )
        snap = compute_window_snapshot(cfg.symbol, candles, cfg.window_minutes, source=source)
        title = f"✅ WLD 24h监控已启动"
        body = (
            f"监控币种: {cfg.symbol} (币安永续)\n"
            f"当前价格: {snap.current_price:.4f} USDT\n"
            f"当前{cfg.window_minutes}m涨跌: {snap.change_pct:+.2f}%\n"
            f"触发条件: {cfg.window_minutes}分钟涨幅 ≥ +{cfg.threshold_pct:.2f}% (冷却{cfg.cooldown_seconds}s)"
        )
        resp = send_bark(cfg.bark, title, body) if cfg.bark.enabled else {"skipped": "bark_disabled"}
        logger.info("Test Bark sent: %s", resp)
        return 0

    if args.once:
        status = run_poll_once(cfg, logger)
        logger.info("Poll once: price=%.4f change=%+.2f%%", status["price"], status["change_pct"])
        return 0

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    logger.info(
        "Started WLD monitor (pid=%s, symbol=%s, window=%sm, threshold=+%.2f%%, poll=%ss, cooldown=%ss)",
        os.getpid(), cfg.symbol, cfg.window_minutes, cfg.threshold_pct, cfg.poll_seconds, cfg.cooldown_seconds,
    )

    while not STOP:
        try:
            run_poll_once(cfg, logger)
        except Exception as exc:
            logger.error("Poll error: %s", exc)
            prev = load_json(STATUS_PATH, {})
            prev.update({
                "pid": os.getpid(),
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "last_error": str(exc),
            })
            save_json_atomic(STATUS_PATH, prev)
        for _ in range(cfg.poll_seconds):
            if STOP:
                break
            time.sleep(1)

    logger.info("Stopped WLD monitor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
