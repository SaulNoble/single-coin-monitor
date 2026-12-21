"""Configuration loading and state persistence."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BarkConfig:
    url: str
    enabled: bool = True
    group: str = "wld-monitor"
    level: str = "timeSensitive"
    sound: str = "alarm"
    call: bool = False
    click_url: str = "https://www.binance.com/zh-CN/futures/WLDUSDT"


@dataclass(frozen=True)
class MonitorConfig:
    symbol: str
    api_base: str
    window_minutes: int
    threshold_pct: float
    poll_seconds: int
    cooldown_seconds: int
    timeout_seconds: int
    bark: BarkConfig
    window15_minutes: int = 15
    window15_threshold_pct: float = 2.0
    drop5_threshold_pct: float = 1.0
    drop15_threshold_pct: float = 1.5
    drop60_threshold_pct: float = 2.0
    bull5m_lookback: int = 10
    bull5m_min_green: int = 6


def load_config(path: Path) -> MonitorConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    bark_raw = raw.get("bark") or {}
    bark_enabled = bool(bark_raw.get("enabled", True))
    bark_url = str(bark_raw.get("url") or "").strip().rstrip("/")
    if bark_enabled and (not bark_url.startswith(("http://", "https://")) or "REPLACE_WITH" in bark_url):
        raise ValueError("Invalid bark.url in config.json")

    return MonitorConfig(
        symbol=str(raw.get("symbol", "WLDUSDT")).strip().upper(),
        api_base=str(raw.get("api_base", "https://fapi.binance.com")).strip().rstrip("/"),
        window_minutes=max(1, int(raw.get("window_minutes", 5))),
        threshold_pct=float(raw.get("threshold_pct", 1.2)),
        window15_minutes=max(1, int(raw.get("window15_minutes", 15))),
        window15_threshold_pct=float(raw.get("window15_threshold_pct", 2.0)),
        drop5_threshold_pct=float(raw.get("drop5_threshold_pct", 1.0)),
        drop15_threshold_pct=float(raw.get("drop15_threshold_pct", 1.5)),
        drop60_threshold_pct=float(raw.get("drop60_threshold_pct", 2.0)),
        bull5m_lookback=max(1, int(raw.get("bull5m_lookback", 10))),
        bull5m_min_green=max(1, int(raw.get("bull5m_min_green", 6))),
        poll_seconds=max(2, int(raw.get("poll_seconds", 10))),
        cooldown_seconds=max(0, int(raw.get("cooldown_seconds", 300))),
        timeout_seconds=max(3, int(raw.get("timeout_seconds", 10))),
        bark=BarkConfig(
            url=bark_url,
            enabled=bark_enabled,
            group=str(bark_raw.get("group", "wld-monitor")).strip(),
            level=str(bark_raw.get("level", "timeSensitive")).strip(),
            sound=str(bark_raw.get("sound", "alarm")).strip(),
            call=bool(bark_raw.get("call", False)),
            click_url=str(bark_raw.get("click_url", "")).strip(),
        ),
    )


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else dict(default)
    except (OSError, ValueError):
        return dict(default)


def save_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)
