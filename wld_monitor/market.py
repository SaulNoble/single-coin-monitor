"""Multi-exchange kline fetcher (Binance Futures/Spot, OKX, Bybit) & 5m calculator."""
from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PriceSnapshot:
    symbol: str
    current_price: float
    ref_price: float
    change_pct: float
    ref_open_ms: int
    latest_open_ms: int
    fetched_ms: int
    source: str = "binance_futures"


def _positive_float(value: Any) -> float | None:
    try:
        num = float(value)
        return num if math.isfinite(num) and num > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _get_json(url: str, timeout: int) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "WLDMonitor/2.0"})
    for direct in (False, True):
        opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if direct
            else urllib.request.build_opener()
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, TimeoutError):
            if direct:
                raise


def _fetch_binance(base: str, path: str, symbol: str, limit: int, timeout: int) -> list[list[Any]]:
    q = urllib.parse.urlencode({"symbol": symbol, "interval": "1m", "limit": limit})
    data = _get_json(f"{base}{path}?{q}", timeout)
    if not isinstance(data, list) or len(data) < 2:
        raise ValueError("Invalid Binance kline response")
    return [[int(r[0]), r[1], r[2], r[3], r[4]] for r in data]


def _fetch_okx(symbol: str, limit: int, timeout: int) -> list[list[Any]]:
    base = symbol.removesuffix("USDT")
    q = urllib.parse.urlencode({"instId": f"{base}-USDT-SWAP", "bar": "1m", "limit": limit})
    payload = _get_json(f"https://www.okx.com/api/v5/market/candles?{q}", timeout)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("Invalid OKX kline response")
    return [[int(r[0]), r[1], r[2], r[3], r[4]] for r in rows]


def _fetch_bybit(symbol: str, limit: int, timeout: int) -> list[list[Any]]:
    q = urllib.parse.urlencode({"category": "linear", "symbol": symbol, "interval": "1", "limit": limit})
    payload = _get_json(f"https://api.bybit.com/v5/market/kline?{q}", timeout)
    rows = (payload.get("result") or {}).get("list") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("Invalid Bybit kline response")
    return [[int(r[0]), r[1], r[2], r[3], r[4]] for r in rows]


def fetch_klines_with_failover(
    api_base: str, symbol: str, window_minutes: int = 5, timeout: int = 8
) -> tuple[str, list[list[Any]]]:
    limit = max(window_minutes + 3, 8)
    providers = [
        ("binance_futures", lambda: _fetch_binance(api_base, "/fapi/v1/klines", symbol, limit, timeout)),
        ("binance_spot", lambda: _fetch_binance("https://api.binance.com", "/api/v3/klines", symbol, limit, timeout)),
        ("okx_swap", lambda: _fetch_okx(symbol, limit, timeout)),
        ("bybit_linear", lambda: _fetch_bybit(symbol, limit, timeout)),
    ]
    errors: list[str] = []
    for name, fn in providers:
        try:
            return name, fn()
        except Exception as exc:
            errors.append(f"{name}:{exc}")
    raise RuntimeError("All sources failed: " + " | ".join(errors[:3]))


def compute_window_snapshot(
    symbol: str,
    candles: list[list[Any]],
    window_minutes: int = 5,
    now_ms: int | None = None,
    source: str = "binance_futures",
) -> PriceSnapshot:
    if not isinstance(candles, list) or len(candles) < 2:
        raise ValueError("Insufficient kline data")
    parsed: list[tuple[int, float, float]] = []
    for row in candles:
        try:
            open_ms = int(row[0])
            open_px, close_px = _positive_float(row[1]), _positive_float(row[4])
        except (IndexError, TypeError, ValueError):
            continue
        if open_px is not None and close_px is not None:
            parsed.append((open_ms, open_px, close_px))
    if len(parsed) < 2:
        raise ValueError("Parsed kline data is insufficient")

    parsed.sort(key=lambda item: item[0])
    latest_open_ms, _, current_price = parsed[-1]
    effective_now = now_ms if now_ms is not None else int(time.time() * 1000)
    target_open_ms = ((effective_now - window_minutes * 60_000 + 59_999) // 60_000) * 60_000
    by_open = {open_ms: open_px for open_ms, open_px, _ in parsed}
    if target_open_ms in by_open:
        ref_open_ms, ref_price = target_open_ms, by_open[target_open_ms]
    else:
        ref_open_ms, ref_price, _ = parsed[max(0, len(parsed) - window_minutes - 1)]

    return PriceSnapshot(
        symbol=symbol,
        current_price=current_price,
        ref_price=ref_price,
        change_pct=(current_price - ref_price) / ref_price * 100.0,
        ref_open_ms=ref_open_ms,
        latest_open_ms=latest_open_ms,
        fetched_ms=effective_now,
        source=source,
    )


def count_recent_green_5m(
    candles: list[list[Any]],
    lookback: int = 10,
    now_ms: int | None = None,
) -> tuple[int, int]:
    """Aggregate 1m candles into completed 5m bars and count bullish (close > open) bars."""
    effective_now = now_ms if now_ms is not None else int(time.time() * 1000)
    current_bucket = (effective_now // 300_000) * 300_000
    buckets: dict[int, list[tuple[int, float, float]]] = {}
    for row in candles:
        try:
            open_ms = int(row[0])
            open_px, close_px = _positive_float(row[1]), _positive_float(row[4])
        except (IndexError, TypeError, ValueError):
            continue
        if open_px is None or close_px is None or open_ms >= current_bucket:
            continue
        b = (open_ms // 300_000) * 300_000
        buckets.setdefault(b, []).append((open_ms, open_px, close_px))

    completed = sorted(buckets.keys())[-lookback:]
    green = 0
    for b in completed:
        bars = sorted(buckets[b], key=lambda item: item[0])
        if bars[-1][2] > bars[0][1]:
            green += 1
    return green, len(completed)
