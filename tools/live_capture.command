#!/bin/bash
# macOS: double-click to start live capture. The steps are in live_capture.sh beside this file.
exec "$(dirname "$0")/live_capture.sh" "$@"
