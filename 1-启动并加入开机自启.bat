@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "config.json" (
    copy /Y "config.example.json" "config.json" >nul
    echo [提示] 已生成 config.json，请先编辑填入你的 Bark Key 或调整参数后再运行。
    pause
    exit /b 1
)

set "PYW="
for /f "delims=" %%i in ('where pythonw.exe 2^>nul') do (
    set "PYW=%%i"
    goto :found_pyw
)
:found_pyw
if "%PYW%"=="" (
    echo [错误] 未在 PATH 中找到 pythonw.exe，请先安装 Python 3.10+ 并勾选 Add to PATH。
    pause
    exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root='%~dp0'.TrimEnd('\'); $pyw='%PYW%';" ^
  "$tLogon=New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME;" ^
  "$tWatch=New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(10) -RepetitionInterval (New-TimeSpan -Minutes 1);" ^
  "$p=New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited;" ^
  "$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew;" ^
  "$a1=New-ScheduledTaskAction -Execute $pyw -Argument \"-B `\"$root\monitor.py`\"\" -WorkingDirectory $root;" ^
  "$a2=New-ScheduledTaskAction -Execute $pyw -Argument \"-B `\"$root\wld_widget.py`\"\" -WorkingDirectory $root;" ^
  "Register-ScheduledTask -TaskName 'WLD-24h-Monitor' -Action $a1 -Trigger @($tLogon,$tWatch) -Principal $p -Settings $s -Force | Out-Null;" ^
  "Register-ScheduledTask -TaskName 'WLD-Price-Widget' -Action $a2 -Trigger @($tLogon,$tWatch) -Principal $p -Settings $s -Force | Out-Null;" ^
  "Start-ScheduledTask -TaskName 'WLD-24h-Monitor'; Start-ScheduledTask -TaskName 'WLD-Price-Widget'"
timeout /t 2 /nobreak >nul
python -X utf8 check_status.py
pause
