#!/bin/bash
set -euo pipefail

LABEL="com.ndhoang2003.tournament-registration-agent"
PLIST_PATH="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)" "$PLIST_PATH" \
  >/dev/null 2>&1 || true

rm -f "$PLIST_PATH"

echo "Removed daily tournament scan schedule."