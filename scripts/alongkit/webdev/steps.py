#!/usr/bin/env python3
"""alongkit.webdev.steps - Step execution engine, password safety gate, and synthetic uploads."""

from __future__ import annotations

import json
import os
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from . import locators, probes, redact, session

KNOWN_STEP_ACTIONS = frozenset({
    "goto",
    "navigate",
    "click",
    "dblclick",
    "hover",
    "fill",
    "type",
    "press",
    "back",
    "forward",
    "reload",
    "upload",
    "eval",
    "wait_for",
    "route",
    "assert_visible",
    "assert_hidden",
    "assert_text",
    "assert_no_console_errors",
    "assert_no_failed_requests",
    "screenshot",
    "viewport",
    "set_viewport",
})


def step_execution_errors() -> Tuple[type, ...]:
    """Return narrow exception tuple covering step failures including Playwright's Error."""
    base: Tuple[type, ...] = (
        RuntimeError,
        AssertionError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
        TimeoutError,
    )
    try:
        from playwright.sync_api import Error as PlaywrightError
        return base + (PlaywrightError,)
    except ImportError:
        return base


def resolve_step_action(step: Any) -> Optional[str]:
    """Return canonical action name for a step dict, or None if unrecognized."""
    if not isinstance(step, dict) or not step:
        return None
    explicit = step.get("action")
    if explicit is not None:
        if isinstance(explicit, str) and explicit in KNOWN_STEP_ACTIONS:
            return explicit
        return None
    for key in step:
        if key in KNOWN_STEP_ACTIONS:
            return key
    return None


def validate_step(step: Any) -> str:
    """Validate step dict and return its canonical action name, or raise ValueError."""
    action = resolve_step_action(step)
    if not action:
        raise ValueError(
            f"Unknown or invalid webdev step: {step!r}. "
            "Use a valid action (goto, click, fill, assert_visible, wait_for, screenshot, etc.) "
            "or CLI flags (--goto, --click, --fill, --screenshot)."
        )
    if action in ("goto", "navigate"):
        url = step.get("url") or step.get("goto") or step.get("navigate")
        if not isinstance(url, str) or not url.strip():
            raise ValueError(f"Step '{action}' requires a non-empty URL string: {step!r}")
    elif action in ("click", "dblclick", "hover"):
        target = step.get("selector") or step.get("locator") or step.get(action)
        if not target:
            raise ValueError(f"Step '{action}' requires a target selector or locator: {step!r}")
    elif action in ("fill", "type"):
        raw = step.get(action)
        target = step.get("selector") or step.get("locator")
        if not target and isinstance(raw, dict) and ("locator" in raw or "selector" in raw):
            target = raw.get("selector") or raw.get("locator")
        elif not target:
            target = raw
        if not target:
            raise ValueError(f"Step '{action}' requires a target selector or locator: {step!r}")
    return action


def generate_synthetic_fixture(kind: str = "png", size_kb: int = 1, name: Optional[str] = None) -> str:
    """Generate a temporary synthetic fixture file of specified kind and approximate size."""
    filename = name or f"synthetic_{int(time.time())}.{kind}"
    tmp_path = os.path.join(tempfile.gettempdir(), filename)
    target_bytes = max(1, size_kb) * 1024

    if kind.lower() in ("png", "jpg", "jpeg"):
        # 1x1 transparent PNG header + padding
        header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
        padding = b"\x00" * max(0, target_bytes - len(header))
        payload = header + padding
    elif kind.lower() == "txt":
        payload = (b"Generated test fixture line.\n" * (target_bytes // 30 + 1))[:target_bytes]
    else:
        payload = b"\x00" * target_bytes

    with open(tmp_path, "wb") as f:
        f.write(payload)
    return tmp_path


def execute_step(
    page: Any,
    step: Dict[str, Any],
    harvester: Optional[Any] = None,
    redactor: Optional[redact.Redactor] = None,
    test_credentials: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Execute a single declarative step against Playwright Page."""
    action = validate_step(step)

    locators.validate_coordinates_allowed(step)

    # REQ-3 Password safety check
    if action in ("fill", "type"):
        raw_spec = step.get(action)
        if isinstance(raw_spec, dict) and ("locator" in raw_spec or "selector" in raw_spec) and ("text" in raw_spec or "value" in raw_spec):
            target_spec = raw_spec.get("selector") or raw_spec.get("locator")
            val = raw_spec.get("value", raw_spec.get("text", ""))
        else:
            target_spec = step.get("selector") or step.get("locator") or raw_spec
            val = step.get("value", "")
        if target_spec:
            loc = locators.resolve_playwright_locator(page, target_spec)
            try:
                el_type = loc.evaluate("e => (e.getAttribute('type') || '').toLowerCase()")
                if el_type == "password":
                    # Check if value came from test_credentials
                    allowed_values = set((test_credentials or {}).values())
                    if val not in allowed_values and not str(val).startswith("***"):
                        raise ValueError(
                            "Refusing to fill password field with literal password value. "
                            "Test credentials must come from declared test_credentials / .env (REQ-3)."
                        )
            except Exception as exc:
                if "Refusing to fill" in str(exc):
                    raise

    if action in ("goto", "navigate"):
        url = step.get("url") or step.get("goto") or step.get("navigate")
        page.goto(url)
        return {"action": "goto", "url": url, "ok": True}

    if action == "click":
        target = step.get("selector") or step.get("locator") or step.get("click")
        loc = locators.resolve_playwright_locator(page, target)
        if "at" in step:
            at = step["at"]
            loc.click(position={"x": at["x"], "y": at["y"]})
        else:
            loc.click()
        return {"action": "click", "ok": True}

    if action == "dblclick":
        target = step.get("selector") or step.get("locator") or step.get("dblclick")
        loc = locators.resolve_playwright_locator(page, target)
        loc.dblclick()
        return {"action": "dblclick", "ok": True}

    if action == "hover":
        target = step.get("selector") or step.get("locator") or step.get("hover")
        loc = locators.resolve_playwright_locator(page, target)
        loc.hover()
        return {"action": "hover", "ok": True}

    if action == "fill":
        raw_spec = step.get("fill")
        if isinstance(raw_spec, dict) and ("locator" in raw_spec or "selector" in raw_spec) and ("text" in raw_spec or "value" in raw_spec):
            target = raw_spec.get("selector") or raw_spec.get("locator")
            val = raw_spec.get("value", raw_spec.get("text", ""))
        else:
            target = step.get("selector") or step.get("locator") or raw_spec
            val = step.get("value", "")
        loc = locators.resolve_playwright_locator(page, target)
        loc.fill(str(val))
        return {"action": "fill", "ok": True}

    if action == "type":
        raw_spec = step.get("type")
        if isinstance(raw_spec, dict) and ("locator" in raw_spec or "selector" in raw_spec) and ("text" in raw_spec or "value" in raw_spec):
            target = raw_spec.get("selector") or raw_spec.get("locator")
            val = raw_spec.get("value", raw_spec.get("text", ""))
        else:
            target = step.get("selector") or step.get("locator") or raw_spec
            val = step.get("value", "")
        delay = float(step.get("delay", 20))
        loc = locators.resolve_playwright_locator(page, target)
        loc.type(str(val), delay=delay)
        return {"action": "type", "ok": True}

    if action == "press":
        key = step.get("key") or step.get("press")
        repeat = int(step.get("repeat", 1))
        target = step.get("selector") or step.get("locator")
        for _ in range(repeat):
            if target:
                loc = locators.resolve_playwright_locator(page, target)
                loc.press(key)
            else:
                page.keyboard.press(key)
        return {"action": "press", "key": key, "repeat": repeat, "ok": True}

    if action in ("back", "forward", "reload"):
        if action == "back":
            page.go_back()
        elif action == "forward":
            page.go_forward()
        else:
            page.reload()
        return {"action": action, "ok": True}

    if action == "upload":
        target = step.get("selector") or step.get("locator") or step.get("upload")
        loc = locators.resolve_playwright_locator(page, target)
        if "generate" in step:
            g = step["generate"]
            file_path = generate_synthetic_fixture(
                kind=g.get("kind", "png"),
                size_kb=g.get("size_kb", 1),
                name=g.get("name"),
            )
        else:
            file_path = step.get("file") or step.get("path")
        loc.set_input_files(file_path)
        return {"action": "upload", "file": file_path, "ok": True}

    if action == "eval":
        expr = step.get("expr") or step.get("eval")
        res = page.evaluate(expr)
        if "expect" in step:
            exp = step["expect"]
            if isinstance(exp, dict) and "$" in exp:
                expected_val = exp["$"]
                if res != expected_val:
                    raise AssertionError(f"Eval assertion failed: expected {expected_val!r}, got {res!r}")
            elif isinstance(exp, dict) and "$.self" in exp:
                if not isinstance(res, dict) or res.get("self") != exp["$.self"]:
                    raise AssertionError(f"Eval covered_by assertion failed: expected {exp['$.self']}, got {res}")
            elif isinstance(exp, dict) and "$.overflow" in exp:
                if not isinstance(res, dict) or res.get("overflow") != exp["$.overflow"]:
                    raise AssertionError(f"Eval overflow assertion failed: expected {exp['$.overflow']}, got {res}")
        return {"action": "eval", "result": res, "ok": True}

    if action == "assert_visible":
        target = step.get("selector") or step.get("locator") or step.get("assert_visible")
        loc = locators.resolve_playwright_locator(page, target)
        if not loc.is_visible():
            raise AssertionError(f"Element not visible: {locators.describe_locator(target)}")
        return {"action": "assert_visible", "ok": True}

    if action == "assert_hidden":
        target = step.get("selector") or step.get("locator") or step.get("assert_hidden")
        loc = locators.resolve_playwright_locator(page, target)
        if loc.is_visible():
            raise AssertionError(f"Element is unexpectedly visible: {locators.describe_locator(target)}")
        return {"action": "assert_hidden", "ok": True}

    if action == "assert_text":
        target = step.get("selector") or step.get("locator") or step.get("assert_text")
        contains = step.get("contains")
        exact = step.get("exact")
        loc = locators.resolve_playwright_locator(page, target)
        text = loc.inner_text()
        if contains and contains not in text:
            raise AssertionError(f"Text mismatch: expected {contains!r} to be in {text!r}")
        if exact and exact != text:
            raise AssertionError(f"Text mismatch: expected {exact!r}, got {text!r}")
        return {"action": "assert_text", "ok": True}

    if action == "route":
        route_spec = step.get("route") or step
        url_pat = route_spec.get("url", "**/*")
        fulfill = route_spec.get("fulfill")
        abort = route_spec.get("abort")

        def _handler(route: Any) -> None:
            if abort:
                route.abort(abort if isinstance(abort, str) else "failed")
            elif fulfill:
                status = fulfill.get("status", 200)
                body = fulfill.get("body", "OK")
                headers = fulfill.get("headers", {})
                route.fulfill(status=status, body=str(body), headers=headers)
            else:
                route.continue_()

        page.route(url_pat, _handler)
        return {"action": "route", "url": url_pat, "ok": True}

    if action == "assert_no_console_errors":
        if harvester:
            errors = harvester.filtered_console_errors()
            if errors:
                err_text = "; ".join(f"[{e.level}] {e.text}" for e in errors)
                raise AssertionError(f"Console errors detected: {err_text}")
        return {"action": "assert_no_console_errors", "ok": True}

    if action == "assert_no_failed_requests":
        if harvester:
            failures = harvester.filtered_failed_requests()
            if failures:
                fail_text = "; ".join(f"{f.method} {f.url} ({f.status or f.failure_text})" for f in failures)
                raise AssertionError(f"Failed network requests detected: {fail_text}")
        return {"action": "assert_no_failed_requests", "ok": True}

    if action == "wait_for":
        spec = step.get("wait_for")
        timeout_ms = int(step.get("timeout_ms") or (spec.get("timeout_ms") if isinstance(spec, dict) else 0) or (spec if isinstance(spec, (int, float)) else 0) or 1000)
        selector = step.get("selector") or step.get("locator") or (spec.get("selector") if isinstance(spec, dict) else None)
        url_pat = step.get("url") or (spec.get("url") if isinstance(spec, dict) else None)
        if selector:
            loc = locators.resolve_playwright_locator(page, selector)
            if hasattr(loc, "wait_for"):
                loc.wait_for(timeout=timeout_ms)
        elif url_pat:
            if hasattr(page, "wait_for_url"):
                page.wait_for_url(url_pat, timeout=timeout_ms)
        else:
            if hasattr(page, "wait_for_timeout"):
                page.wait_for_timeout(timeout_ms)
            elif os.environ.get("ALONG_WEBDEV_HERMETIC") != "1":
                time.sleep(min(timeout_ms / 1000.0, 30.0))
        return {"action": "wait_for", "timeout_ms": timeout_ms, "ok": True}

    if action in ("viewport", "set_viewport"):
        vp_spec = step.get("viewport") or step.get("set_viewport") or step
        vp_opts = session.parse_viewport_spec(vp_spec)
        if hasattr(page, "set_viewport_size"):
            page.set_viewport_size(vp_opts["viewport"])
        return {"action": "viewport", "viewport": vp_opts["viewport"], "ok": True}

    if action == "screenshot":
        spec = step.get("screenshot")
        out_path = None
        if isinstance(spec, dict):
            out_path = spec.get("out") or spec.get("path")
        elif isinstance(spec, str):
            out_path = spec
        if not out_path:
            out_path = step.get("out") or step.get("path") or "screenshot.png"
        abs_path = os.path.abspath(out_path)
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        page.screenshot(path=abs_path)
        return {"action": "screenshot", "path": abs_path, "ok": True}

    raise ValueError(f"Unsupported webdev step action: {action!r}")
