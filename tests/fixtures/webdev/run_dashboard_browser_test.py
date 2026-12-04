#!/usr/bin/env python3
"""Example: run Along Dashboard browser test via `along webdev` and save per-session screenshots in testing/<session>/."""

from __future__ import annotations

import os
import subprocess
import sys
import time


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    session_id = time.strftime("session-%Y%m%d-%H%M%S")
    session_dir = os.path.join(repo_root, "testing", session_id)
    os.makedirs(session_dir, exist_ok=True)

    webdev_script = os.path.join(repo_root, "scripts", "along_webdev.py")
    scenario_path = os.path.join(here, "webdev-dashboard-test.yaml")

    print(f"-> Running Along Dashboard browser test (session: {session_id})")
    print(f"-> Screenshots will be saved to: {session_dir}")

    try:
        res = subprocess.run(
            [
                sys.executable,
                webdev_script,
                "run",
                scenario_path,
                "--keep-evidence",
                session_dir,
            ],
            cwd=repo_root,
        )
        return res.returncode
    finally:
        # Stop the dashboard service cleanly after the test run
        subprocess.run(
            [sys.executable, webdev_script, "serve", "down", "dashboard"],
            cwd=repo_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    raise SystemExit(main())
