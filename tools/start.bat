@echo off
rem Start IDS-MTran Console for this computer only (127.0.0.1), with live capture allowed.
rem UNTESTED on Windows: written from the Python and Streamlit documentation.
setlocal
cd /d "%~dp0\.."
if not exist .venv\Scripts\python.exe (
  echo Creating the project's own Python environment in .venv, first run only.
  py -3.12 -m venv .venv
  if errorlevel 1 (
    echo Python 3.12 was not found. Install it from python.org and tick "Add python.exe to PATH".
    pause
    exit /b 1
  )
)
echo Installing what the app needs. The first time takes a few minutes.
.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m idsc.doctor
if errorlevel 1 (
  echo Fix the problems above, then run this again.
  pause
  exit /b 1
)
echo Starting the app at http://localhost:8501 (this computer only). Press Ctrl+C to stop.
set IDSC_LOCAL_CAPTURE=1
rem headless skips Streamlit's first-run email prompt; this opens the browser instead
start "" /b .venv\Scripts\python.exe -c "import time, webbrowser; time.sleep(4); webbrowser.open('http://localhost:8501')"
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
