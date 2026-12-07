@echo off
rem IDS-MTran live capture for Windows: this computer's own traffic, headers only.
rem UNTESTED: written from the dumpcap and Npcap documentation, never run by the team.
rem Needs Wireshark, which installs dumpcap and Npcap. Only dumpcap reads the network.
rem It never sends, crafts, replays or scans traffic.
setlocal EnableDelayedExpansion
cd /d "%~dp0\.."
set "PATH=%ProgramFiles%\Wireshark;%PATH%"
if not exist .venv\Scripts\python.exe (
  echo The project's Python environment is missing. Run tools\start.bat first.
  pause
  exit /b 1
)
where dumpcap >nul 2>nul
if errorlevel 1 (
  echo dumpcap was not found. Install Wireshark from wireshark.org with Npcap, then run this again.
  pause
  exit /b 1
)
echo Network interfaces on this computer:
dumpcap -D
set "IFACE="
set /p "IFACE=Type the number of your Wi-Fi or Ethernet interface and press Enter: "
rem The sensor checks the answer against a fixed pattern and the list above before it is used.
.venv\Scripts\python.exe -m idsc.capture --find-iface --iface "!IFACE!" >nul
if errorlevel 1 (
  pause
  exit /b 1
)
echo.
echo What it does: reads this computer's own traffic on interface !IFACE!, keeps the first
echo 128 bytes of each packet (headers, never content), hashes every address and writes
echo connection summaries to live\events.jsonl for the app on this computer.
echo What it never does: send, craft, replay or scan traffic, or send anything to the internet.
echo Only capture your own computer on a network you are allowed to monitor.
echo Stop with Ctrl+C. Delete the data with Clear live data on the Live page, or delete live\.
echo.
pause
dumpcap -i %IFACE% -p -s 128 -f "ip or ip6" -P -q -w - | .venv\Scripts\python.exe -m idsc.capture --stdin --iface %IFACE% --out live\events.jsonl
echo Capture stopped. Summaries stay in live\ until you clear them.
pause
