#!/usr/bin/env bash
# Share the console from this laptop: starts the app and prints a public https link for a partner.
# The link works while this script runs and the laptop is awake and online; Ctrl+C stops both.
# Anyone with the link can use the app. Each visitor gets their own data (per-session store).
# Live capture is switched off while sharing, so a visitor can never read this network's traffic.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v cloudflared >/dev/null || { echo "Install cloudflared first: brew install cloudflared"; exit 1; }
PORT="${PORT:-8600}"

IDSC_HOSTED=1 .venv/bin/streamlit run app.py --server.port "$PORT" --server.headless true \
  --browser.gatherUsageStats false >/tmp/idsc-share-app.log 2>&1 &
APP=$!
trap 'kill "$APP" 2>/dev/null' EXIT

until curl -fs "http://localhost:$PORT/_stcore/health" >/dev/null; do
  kill -0 "$APP" 2>/dev/null || { echo "The app did not start; see /tmp/idsc-share-app.log"; exit 1; }
  sleep 0.5
done
echo "App running on http://localhost:$PORT. Opening a public link..."

# A free Cloudflare quick tunnel: no account, a new random address each run.
cloudflared tunnel --no-autoupdate --url "http://localhost:$PORT" 2>&1 | while IFS= read -r line; do
  case "$line" in
    *https://*.trycloudflare.com*)
      url=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' <<<"$line")
      echo
      echo "Send this link to your partner: $url"
      echo "Keep this window open. Press Ctrl+C to stop sharing."
      ;;
  esac
done
