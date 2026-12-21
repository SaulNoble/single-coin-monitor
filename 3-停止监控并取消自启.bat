@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "foreach ($n in 'WLD-24h-Monitor','WLD-Price-Widget') {" ^
  "  Stop-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue;" ^
  "  Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue" ^
  "}"
for %%f in ("state\monitor.pid" "state\widget.pid") do (
    if exist %%f (
        set /p OLD_PID=<%%f
        if not "!OLD_PID!"=="" taskkill /PID !OLD_PID! /F >nul 2>nul
        del /F /Q %%f >nul 2>nul
    )
)
echo [完成] 已停止单币监控与桌面悬浮窗，并取消开机自启。
pause
