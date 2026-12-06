#!/usr/bin/env python3
"""Interactive human-in-the-loop Along Dashboard demo powered by `alongkit.webdev` (`wait_for_user` HUD).

Usage:
  # Live interactive mode (opens visible Chrome window with floating HUD prompt; waits for user input):
  python tests/fixtures/webdev/demo_dashboard_interactive.py

  # Automated simulation mode (exercises the exact same HUD + DOM condition flow without human blocking):
  python tests/fixtures/webdev/demo_dashboard_interactive.py --simulate
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict


def build_interactive_scenario(out_shot: str, simulate: bool) -> Dict[str, Any]:
    """Construct declarative scenario demonstrating automated navigation + human-in-the-loop input."""
    wait_user_step: Dict[str, Any] = {
        "message": (
            "Type any filter query into 'Filter issues...' (for example 'gate' or 'webdev'), "
            "then click Continue to resume automated verification."
        ),
        "button_label": "Continue Verification",
        "until_js": (
            "() => {"
            "  const el = document.querySelector('input[placeholder=\"Filter issues...\"]');"
            "  return Boolean(el && el.value.trim().length > 0);"
            "}"
        ),
        "capture_js": (
            "() => {"
            "  const el = document.querySelector('input[placeholder=\"Filter issues...\"]');"
            "  return {"
            "    query: el ? el.value : '',"
            "    mainPreview: (document.querySelector('main')?.innerText || '').slice(0, 160)"
            "  };"
            "}"
        ),
        "timeout_ms": 180000,
    }

    if simulate:
        # Simulate real React controlled input event + click on the Shadow-DOM HUD Continue button
        wait_user_step["simulate_js"] = (
            "() => {"
            "  const input = document.querySelector('input[placeholder=\"Filter issues...\"]');"
            "  if (input) {"
            "    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
            "    setter.call(input, 'webdev');"
            "    input.dispatchEvent(new Event('input', { bubbles: true }));"
            "  }"
            "}"
        )

    return {
        "meta": {
            "issue": "feat--webdev-dashboard-visual-testing",
            "title": "Interactive Dashboard Human-in-the-Loop Demo",
        },
        "services": ["dashboard"],
        "defaults": {
            "origins": ["http://127.0.0.1:8765", "http://localhost:8765"],
            "viewport": "desktop-1440x900",
            "theme": "light",
        },
        "checks": [
            {
                "id": "DEMO-1",
                "title": "Navigate to Issues tab, hand off to user via HUD, then verify filtered UI",
                "steps": [
                    {"goto": "http://127.0.0.1:8765/"},
                    {"wait_for": {"network_idle": True, "idle_ms": 300, "timeout_ms": 10000}},
                    {"wait_for": {"js": "() => document.querySelectorAll('[role=tab]').length >= 5", "timeout_ms": 8000}},
                    {"click": {"role": "tab", "name": "Issues & Kanban"}},
                    {"wait_for": {"selector": {"placeholder": "Filter issues..."}, "state": "visible", "timeout_ms": 5000}},
                    {"click": {"placeholder": "Filter issues..."}},
                    {"wait_for_user": wait_user_step},
                    {
                        "eval": {
                            "expr": (
                                "() => ({"
                                "  hasQuery: Boolean(document.querySelector('input[placeholder=\"Filter issues...\"]')?.value.trim()),"
                                "  overflow: document.documentElement.scrollWidth > window.innerWidth"
                                "})"
                            ),
                            "expect": {
                                "$.hasQuery": True,
                                "$.overflow": False,
                            },
                        }
                    },
                    {"assert_no_console_errors": True},
                    {"screenshot": out_shot},
                ],
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run interactive Along Dashboard WebDev demo.")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Simulate user input and HUD confirmation automatically (for non-interactive testing).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser headless (valid only with --simulate).",
    )
    args = parser.parse_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    session_id = time.strftime("interactive-%Y%m%d-%H%M%S")
    session_dir = os.path.join(repo_root, "testing", session_id)
    os.makedirs(session_dir, exist_ok=True)

    final_shot = os.path.join(session_dir, "interactive-after-user-input.png")
    scenario_dict = build_interactive_scenario(out_shot=final_shot, simulate=args.simulate)

    scenario_file = os.path.join(session_dir, "interactive-demo-scenario.json")
    with open(scenario_file, "w", encoding="utf-8") as f:
        json.dump(scenario_dict, f, indent=2)

    webdev_script = os.path.join(repo_root, "scripts", "along_webdev.py")
    cmd = [
        sys.executable,
        webdev_script,
        "run",
        scenario_file,
        "--keep-evidence",
        session_dir,
    ]
    if not args.headless:
        cmd.append("--headed")

    mode_label = "SIMULATED" if args.simulate else "LIVE INTERACTIVE (HEADED)"
    print(f"-> Starting Along Dashboard WebDev demo [{mode_label}]")
    print(f"-> Evidence directory: {session_dir}")

    try:
        res = subprocess.run(cmd, cwd=repo_root)
        if res.returncode == 0:
            print(f"-> Demo completed cleanly. Final screenshot: {final_shot}")
        return res.returncode
    finally:
        subprocess.run(
            [sys.executable, webdev_script, "serve", "down", "dashboard"],
            cwd=repo_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    raise SystemExit(main())
