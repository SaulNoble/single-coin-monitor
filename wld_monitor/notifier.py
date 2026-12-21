"""Bark push notification sender with proxy-to-direct fallback."""
from __future__ import annotations

import json
import math
import struct
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any

try:
    import winsound
except ImportError:
    winsound = None

from wld_monitor.config import BarkConfig

ALARM_WAV_PATH = Path(__file__).resolve().parent.parent / "assets" / "alarm.wav"


def build_bark_payload(bark: BarkConfig, title: str, body: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": title,
        "body": body,
        "group": bark.group,
        "level": bark.level,
        "isArchive": 1,
    }
    if bark.sound:
        payload["sound"] = bark.sound
    if bark.call:
        payload["call"] = "1"
    if bark.level == "critical":
        payload["volume"] = 10
    if bark.click_url.startswith(("http://", "https://")):
        payload["url"] = bark.click_url
    return payload


def _post_json(url: str, payload: dict[str, Any], timeout: int, direct: bool) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "WLDMonitor/1.0",
        },
        method="POST",
    )
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if direct
        else urllib.request.build_opener()
    )
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
    return json.loads(raw) if raw.strip() else {"code": 200}


def send_bark(bark: BarkConfig, title: str, body: str, timeout: int = 15) -> dict[str, Any]:
    payload = build_bark_payload(bark, title, body)
    try:
        return _post_json(bark.url, payload, timeout=timeout, direct=False)
    except (urllib.error.URLError, OSError, TimeoutError):
        return _post_json(bark.url, payload, timeout=timeout, direct=True)


def _ensure_alarm_wav() -> Path:
    if ALARM_WAV_PATH.exists() and ALARM_WAV_PATH.stat().st_size > 1000:
        return ALARM_WAV_PATH
    ALARM_WAV_PATH.parent.mkdir(parents=True, exist_ok=True)
    rate = 44100
    frames = bytearray()
    # 3 rounds of rising siren tones (880 -> 1175 -> 1568 Hz)
    for _ in range(3):
        for freq, dur in ((880.0, 0.16), (1174.66, 0.16), (1567.98, 0.28)):
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / 400.0, (n - i) / 400.0)
                sample = int(28000 * env * math.sin(2.0 * math.pi * freq * i / rate))
                frames.extend(struct.pack("<h", sample))
        frames.extend(b"\x00\x00" * int(rate * 0.12))
    with wave.open(str(ALARM_WAV_PATH), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(frames))
    return ALARM_WAV_PATH


def _play_alarm_sync() -> None:
    if winsound is None:
        return
    try:
        wav_path = _ensure_alarm_wav()
        winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
    except Exception:
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass


def play_alarm_sound() -> None:
    threading.Thread(target=_play_alarm_sync, daemon=True).start()
