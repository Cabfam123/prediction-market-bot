"""Publishes the dashboard data as an annotated git tag named "dashboard".

The dashboard page reads it with the GitHub connector's get_tag tool, which
returns the tag message as plain text. (File contents read through the
connector don't reach the page.) The file itself stays out of the repository so the
research step never comes across market prices or scores in it.

tag() also publishes the version 2 fact sheet's test copy ("facts-test").
"""
import json
import os
import subprocess
import tempfile

from .store import DASHBOARD_JSON, ROOT, log

TAG = "dashboard"
GIT = ["git", "-C", ROOT, "-c", "user.name=prediction-bot",
       "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]


def tag(name, path):
    """Points the annotated tag `name` at HEAD with the text of `path` as its message, and pushes it."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return  # only on GitHub's computers, where the push credentials exist
    made = subprocess.run(GIT + ["tag", "-f", "-a", name, "--cleanup=verbatim", "-F", path, "HEAD"],
                          capture_output=True, text=True)
    if made.returncode:
        log(f"publish: could not make the {name} tag: {made.stderr.strip()[:300]}")
        return
    pushed = subprocess.run(GIT + ["push", "-f", "origin", f"refs/tags/{name}"], capture_output=True, text=True)
    if pushed.returncode:
        log(f"publish: could not push the {name} tag: {pushed.stderr.strip()[:300]}")


def run(now):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    with open(DASHBOARD_JSON, encoding="utf-8") as f:
        text = json.dumps(json.load(f), separators=(",", ":"), ensure_ascii=False)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(text + "\n")
        path = tf.name
    try:
        tag(TAG, path)
    finally:
        os.unlink(path)
