"""Entry point that GitHub Actions runs every hour (see .github/workflows/bot.yml).

The workflow file stays fixed. What happens on each run lives in bot/, so the
bot can be changed without touching the workflow.
"""
import os
import subprocess
import sys


def start_from_latest():
    """On GitHub, start from the newest main, not from the commit that started this run.

    Runs wait in line for each other. A run that waited would otherwise start from
    older data than the run before it saved, and its own results would then clash
    with that run's when saving, and be lost. Nothing here changes any decision."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    here = os.path.dirname(os.path.abspath(__file__))
    if subprocess.run(["git", "-C", here, "fetch", "-q", "origin", "main"]).returncode == 0:
        subprocess.run(["git", "-C", here, "reset", "-q", "--hard", "FETCH_HEAD"])
        print("Started from the newest main:",
              subprocess.run(["git", "-C", here, "log", "-1", "--format=%h %s"], capture_output=True, text=True).stdout.strip())


if __name__ == "__main__":
    print(f"Triggered by: {os.environ.get('GITHUB_EVENT_NAME', 'manual')}")
    start_from_latest()
    from bot import cycle  # imported after the update, so the newest code runs
    sys.exit(cycle.run())
