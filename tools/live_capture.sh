#!/bin/bash
# IDS-MTran live capture: this computer's own traffic, headers only, addresses hashed.
#   tools/live_capture.sh [--iface NAME]      (macOS: double-click tools/live_capture.command)
# Only tcpdump runs with sudo. The Python sensor runs as you. Ctrl+C stops both.
# It never sends, crafts, replays or scans traffic.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

finish() { [ -t 0 ] && read -r -p "Press Enter to close this window. " _; exit "$1"; }
PY=.venv/bin/python
REQUESTED=""
[ "${1:-}" = "--iface" ] && REQUESTED="${2:-}"

if [ ! -x "$PY" ]; then
  echo "The project's Python environment is missing. Run tools/start.command (macOS) or tools/start.sh first."
  finish 1
fi
TCPDUMP=$(command -v tcpdump || true)
[ -z "$TCPDUMP" ] && [ -x /usr/sbin/tcpdump ] && TCPDUMP=/usr/sbin/tcpdump
if [ -z "$TCPDUMP" ]; then
  echo "tcpdump was not found. macOS includes it at /usr/sbin/tcpdump; on Linux install it with: sudo apt install tcpdump"
  finish 1
fi
IFACE=$("$PY" -m idsc.capture --find-iface ${REQUESTED:+--iface "$REQUESTED"}) || finish 1

cat <<TEXT

IDS-MTran live capture on $IFACE

What it does
  - Reads this computer's own network traffic on $IFACE. Not other devices' traffic:
    no promiscuous mode and no monitor mode.
  - Keeps only the first 128 bytes of each packet, the headers. Never the content.
  - Replaces every address with a keyed hash before anything is saved.
  - Writes connection summaries to live/events.jsonl for the app on this computer.

What it never does
  - Send, craft, replay or scan any traffic.
  - Send anything to the internet or to the hosted app.

Why it asks for your password
  The system lets only administrators read from a network interface. sudo applies to
  tcpdump alone; the Python part runs as you.

Only capture your own computer on a network you are allowed to monitor.
Stop with Ctrl+C. Delete the data with Clear live data on the Live page, or delete live/.

TEXT
read -r -p "Press Enter to start, or Ctrl+C to cancel. " _ || finish 1
sudo -v || finish 1  # ask for the password now, not in the middle of the output

ERRLOG=$(mktemp)
trap ':' INT  # let both programs finish cleanly on Ctrl+C, then print the summary below
sudo "$TCPDUMP" -i "$IFACE" -p -n -U -s 128 -w - 'ip or ip6' 2>"$ERRLOG" \
  | "$PY" -m idsc.capture --stdin --iface "$IFACE" --out live/events.jsonl
trap - INT
echo
echo "What tcpdump reported (packets dropped by kernel = packets it could not keep up with):"
sed 's/^/  /' "$ERRLOG"
rm -f "$ERRLOG"
echo "Summaries stay in live/ until you clear them."
finish 0
