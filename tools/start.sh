#!/bin/bash
# Start IDS-MTran Console for this computer only (127.0.0.1), with live capture allowed.
#   tools/start.sh      (macOS: double-click tools/start.command)
# Creates .venv on first run, installs requirements.txt, runs the readiness check, starts the app.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
finish() { [ -t 0 ] && read -r -p "Press Enter to close this window. " _; exit "$1"; }

if [ ! -x .venv/bin/python ]; then
  PYTHON=""
  for candidate in python3.12 python3.13 python3.14 python3; do
    if command -v "$candidate" >/dev/null \
      && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
      PYTHON=$candidate
      break
    fi
  done
  if [ -z "$PYTHON" ]; then
    echo "Python 3.12 or newer was not found. Install Python 3.12 from python.org, then run this again."
    finish 1
  fi
  echo "Creating the project's own Python environment in .venv (first run only)."
  "$PYTHON" -m venv .venv || finish 1
fi
echo "Installing what the app needs. The first time takes a few minutes."
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt || finish 1
.venv/bin/python -m idsc.doctor || { echo "Fix the problems above, then run this again."; finish 1; }
echo
echo "Starting the app at http://localhost:8501 (this computer only). Press Ctrl+C to stop."
# headless skips Streamlit's first-run email prompt; this opens the browser instead
.venv/bin/python -c "import time, webbrowser; time.sleep(3); webbrowser.open('http://localhost:8501')" &
IDSC_LOCAL_CAPTURE=1 exec .venv/bin/python -m streamlit run app.py \
  --server.address 127.0.0.1 --server.port 8501 --server.headless true
