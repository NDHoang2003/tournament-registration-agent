# Tournament Registration Agent

The agent performs one bounded scan cycle per process invocation.
Daily scheduling is handled by macOS launchd.

## Install

```bash
cd ~/tournament-registration-agent

python3 -m venv .venv
source .venv/bin/activate

python -m pip install -r requirements.txt
playwright install chromium