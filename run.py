"""Entry point that GitHub Actions runs every hour (see .github/workflows/bot.yml).

The workflow file stays fixed. What happens on each run lives in bot/, so the
bot can be changed without touching the workflow.
"""
import os
import sys

from bot import cycle

if __name__ == "__main__":
    print(f"Triggered by: {os.environ.get('GITHUB_EVENT_NAME', 'manual')}")
    sys.exit(cycle.run())
