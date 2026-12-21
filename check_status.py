"""Print current status of the WLD 24h monitor."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATUS_PATH = ROOT / "state" / "status.json"
PID_PATH = ROOT / "state" / "monitor.pid"
LOG_PATH = ROOT / "logs" / "wld_monitor.log"


def is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return str(pid) in out


def main() -> None:
    pid = 0
    if PID_PATH.exists():
        try:
            pid = int(PID_PATH.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = 0

    running = is_pid_running(pid)
    print("==========================================")
    print("  WLD 24h 监控运行状态")
    print("==========================================")
    print(f"进程状态 : {'运行中 (PID ' + str(pid) + ')' if running else '未运行'}")

    if STATUS_PATH.exists():
        data = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        print(f"更新时间 : {data.get('updated_at', '-')}")
        print(f"监控币种 : {data.get('symbol', '-')}")
        print(f"当前价格 : {data.get('price', '-')} USDT")
        print(f"5m 基准价: {data.get('ref_price', '-')} USDT")
        chg = data.get("change_pct")
        chg_str = f"{chg:+.2f}%" if isinstance(chg, (int, float)) else "-"
        print(f"5m 涨跌幅: {chg_str} (触发阈值 >= +{data.get('threshold_pct', 1.0)}%)")
        print(f"累计报警 : {data.get('alert_count', 0)} 次 (上次: {data.get('last_alert_at') or '无'})")
        if data.get("last_error"):
            print(f"最近错误 : {data['last_error']}")
    else:
        print("暂无状态文件。")

    if LOG_PATH.exists():
        lines = LOG_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()[-8:]
        print("\n--- 最近日志 ---")
        for line in lines:
            print(line)


if __name__ == "__main__":
    main()
