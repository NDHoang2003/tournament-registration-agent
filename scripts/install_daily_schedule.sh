#!/bin/bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 HH MM" >&2
  echo "Example: $0 08 00" >&2
  exit 2
fi

HOUR="$1"
MINUTE="$2"

if ! [[ "$HOUR" =~ ^[0-9]{1,2}$ && "$MINUTE" =~ ^[0-9]{1,2}$ ]] \
  || (( 10#$HOUR > 23 || 10#$MINUTE > 59 )); then
  echo "Invalid time. Use 24-hour HH MM." >&2
  exit 2
fi

HOUR=$((10#$HOUR))
MINUTE=$((10#$MINUTE))

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$PROJECT_DIR/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
  echo "Virtualenv Python not found: $PYTHON" >&2
  echo "Create .venv and install requirements first." >&2
  exit 1
fi

LABEL="com.ndhoang2003.tournament-registration-agent"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$PLIST_DIR/$LABEL.plist"
LOG_DIR="$PROJECT_DIR/logs"

mkdir -p "$PLIST_DIR" "$LOG_DIR"

python3 - "$PLIST_PATH" "$LABEL" "$PROJECT_DIR" "$PYTHON" "$HOUR" "$MINUTE" "$LOG_DIR" <<'PY'
import plistlib
import sys
from pathlib import Path

(
    plist_path,
    label,
    project_dir,
    python_path,
    hour,
    minute,
    log_dir,
) = sys.argv[1:]

config = {
    "Label": label,
    "ProgramArguments": [
        python_path,
        "main.py",
        "--register",
        "--confirm",
    ],
    "WorkingDirectory": project_dir,
    "StartCalendarInterval": {
        "Hour": int(hour),
        "Minute": int(minute),
    },
    "RunAtLoad": False,
    "StandardOutPath": str(
        Path(log_dir) / "daily-scan.out.log"
    ),
    "StandardErrorPath": str(
        Path(log_dir) / "daily-scan.err.log"
    ),
}

with open(plist_path, "wb") as stream:
    plistlib.dump(config, stream)
PY

launchctl bootout "gui/$(id -u)" "$PLIST_PATH" \
  >/dev/null 2>&1 || true

launchctl enable "gui/$(id -u)/$LABEL"
launchctl bootstrap "gui/$(id -u)" "$PLIST_PATH"

echo "Installed daily scan at $(printf '%02d:%02d' "$HOUR" "$MINUTE")."
echo "Plist: $PLIST_PATH"
echo "Logs: $LOG_DIR/daily-scan.out.log"
echo "Errors: $LOG_DIR/daily-scan.err.log"
echo "The job runs scan-only and exits after one scan cycle."