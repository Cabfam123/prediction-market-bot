"""Entry point that GitHub Actions runs (see .github/workflows/bot.yml).

The workflow file stays fixed. What actually happens on each run lives here,
so the bot can be changed without touching the workflow.
"""
import os
import subprocess
import sys

EVENT = os.environ.get("GITHUB_EVENT_NAME", "manual")


def main():
    print(f"Triggered by: {EVENT}")
    if EVENT == "schedule":
        # The bot is not built yet, so scheduled runs do nothing for now.
        print("Scheduled run - bot not built yet, nothing to do.")
        return 0
    # Push or manual run: the read-only Kalshi connection test.
    return subprocess.call([sys.executable, "tests/kalshi_test.py"])


if __name__ == "__main__":
    sys.exit(main())
