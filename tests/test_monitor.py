import unittest
from datetime import datetime

from wld_monitor.config import BarkConfig
from wld_monitor.evaluator import (
    format_alert_message,
    should_alert,
    should_alert_bull5m,
    should_alert_drop,
)
from wld_monitor.market import compute_window_snapshot, count_recent_green_5m
from wld_monitor.notifier import build_bark_payload


class TestWldMonitor(unittest.TestCase):
    def _make_candles(self, prices, start_ms=1_700_000_040_000):
        # 1m candles: [open_time, open, high, low, close, vol, close_time]
        rows = []
        for idx, (op, cl) in enumerate(prices):
            t0 = start_ms + idx * 60_000
            rows.append([t0, str(op), str(max(op, cl)), str(min(op, cl)), str(cl), "100", t0 + 59_999])
        return rows

    def test_compute_window_snapshot_exact_5m(self):
        # 6 candles: minute 0..5, now is inside minute 5 (+30s)
        start_ms = 1_700_000_040_000  # divisible by 60_000? 1700000040000 / 60000 = 28333334.0
        candles = self._make_candles(
            [(1.00, 1.00), (1.00, 1.002), (1.002, 1.005), (1.005, 1.008), (1.008, 1.010), (1.010, 1.015)],
            start_ms=start_ms,
        )
        now_ms = start_ms + 5 * 60_000 + 30_000
        # target_open_ms = ceil((now_ms - 300_000)/60_000)*60_000 = start_ms + 60_000 (minute 1, open=1.00)
        snap = compute_window_snapshot("WLDUSDT", candles, window_minutes=5, now_ms=now_ms)
        self.assertAlmostEqual(snap.ref_price, 1.00)
        self.assertAlmostEqual(snap.current_price, 1.015)
        self.assertAlmostEqual(snap.change_pct, 1.5, places=4)

    def test_should_alert_threshold_and_cooldown(self):
        start_ms = 1_700_000_040_000
        candles = self._make_candles([(1.0, 1.0)] * 5 + [(1.0, 1.012)], start_ms=start_ms)
        snap = compute_window_snapshot("WLDUSDT", candles, 5, start_ms + 5 * 60_000 + 10_000)

        self.assertTrue(should_alert(snap, 1.0, last_alert_ts=0.0, cooldown_seconds=300, now_ts=1000.0))
        self.assertFalse(should_alert(snap, 1.0, last_alert_ts=800.0, cooldown_seconds=300, now_ts=1000.0))
        self.assertTrue(should_alert(snap, 1.0, last_alert_ts=699.0, cooldown_seconds=300, now_ts=1000.0))
        self.assertFalse(should_alert(snap, 1.5, last_alert_ts=0.0, cooldown_seconds=300, now_ts=1000.0))

    def test_format_and_payload(self):
        start_ms = 1_700_000_040_000
        candles = self._make_candles([(0.20, 0.20)] * 5 + [(0.20, 0.203)], start_ms=start_ms)
        snap = compute_window_snapshot("WLDUSDT", candles, 5, start_ms + 5 * 60_000 + 5_000)
        title, body = format_alert_message(snap, 5, 1.0, datetime(2026, 12, 18, 17, 0, 0))
        self.assertIn("WLD", title)
        self.assertIn("+1.50%", title)
        self.assertIn("0.2030 USDT", body)

        payload = build_bark_payload(BarkConfig(url="https://api.day.app/test"), title, body)
        self.assertEqual(payload["group"], "wld-monitor")
        self.assertEqual(payload["level"], "timeSensitive")
        self.assertEqual(payload["isArchive"], 1)

    def test_should_alert_drop_rules(self):
        start_ms = 1_700_000_040_000
        candles = self._make_candles([(1.0, 1.0)] * 5 + [(1.0, 0.988)], start_ms=start_ms)
        snap = compute_window_snapshot("WLDUSDT", candles, 5, start_ms + 5 * 60_000 + 10_000)
        self.assertTrue(should_alert_drop(snap, 1.0, last_alert_ts=0.0, cooldown_seconds=300, now_ts=1000.0))
        self.assertFalse(should_alert_drop(snap, 1.5, last_alert_ts=0.0, cooldown_seconds=300, now_ts=1000.0))
        title, body = format_alert_message(snap, 60, 2.0, datetime(2026, 12, 21, 20, 35, 0), direction="down")
        self.assertIn("1小时下跌", title)
        self.assertIn("-2.00%", body)

    def test_count_recent_green_5m_and_alert(self):
        # 10 completed 5m buckets (aligned to 300_000ms): 6 tiny green, 4 red
        base = 1_700_000_100_000  # divisible by 300_000
        candles = []
        for b in range(10):
            is_green = b < 6
            op = 1.0000
            cl = 1.0001 if is_green else 0.9999
            for m in range(5):
                t0 = base + (b * 5 + m) * 60_000
                candles.append([t0, str(op), "1.01", "0.99", str(cl), "100", t0 + 59_999])
        now_ms = base + 50 * 60_000 + 30_000
        green, total = count_recent_green_5m(candles, lookback=10, now_ms=now_ms)
        self.assertEqual((green, total), (6, 10))
        self.assertTrue(should_alert_bull5m(green, total, 10, 6, 0.0, 300, 1000.0))
        self.assertFalse(should_alert_bull5m(5, 10, 10, 6, 0.0, 300, 1000.0))


if __name__ == "__main__":
    unittest.main()
