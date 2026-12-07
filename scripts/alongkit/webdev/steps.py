#!/usr/bin/env python3
"""alongkit.webdev.steps - Step execution engine, waiting primitives, scrolling, interactive HUD, and safety gates."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

from .. import profiles
from . import locators, probes, redact, session

EXIT_NEEDS_INPUT: int = 3


class WebdevNeedsInputError(RuntimeError):
    """Raised when wait_for_user cannot proceed without interactive operator input."""

    def __init__(
        self,
        message: str,
        *,
        reason: str = "wait_for_user",
        check_id: Optional[str] = None,
        step_index: Optional[int] = None,
        user_message: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.check_id = check_id
        self.step_index = step_index
        self.user_message = user_message if user_message is not None else message

KNOWN_STEP_ACTIONS = frozenset({
    "goto",
    "navigate",
    "click",
    "dblclick",
    "hover",
    "fill",
    "type",
    "press",
    "scroll",
    "scroll_into_view",
    "back",
    "forward",
    "reload",
    "upload",
    "eval",
    "wait_for",
    "wait_for_user",
    "pause",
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

VALID_WAIT_STATES = frozenset({"visible", "hidden", "attached", "detached"})
VALID_LOAD_STATES = frozenset({"domcontentloaded", "load", "networkidle"})
VALID_SCROLL_POSITIONS = frozenset({"top", "bottom"})
LOCATOR_DICT_KEYS = frozenset({"role", "label", "text", "placeholder", "test_id", "css", "xpath"})

_JSON_PATH_TOKEN_RE = re.compile(r"\.([A-Za-z0-9_-]+)|\[(\d+)\]")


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


def _extract_target_and_opts(step: Dict[str, Any], action_key: str) -> Tuple[Any, Dict[str, Any]]:
    """Extract locator target and merged options from either canonical or shorthand step forms."""
    raw = step.get(action_key)
    top_target = step.get("selector") if step.get("selector") is not None else step.get("locator")
    if isinstance(raw, dict):
        if "selector" in raw or "locator" in raw:
            merged = dict(raw)
            for k, v in step.items():
                if k != action_key and k not in merged:
                    merged[k] = v
            target = merged.get("selector") if merged.get("selector") is not None else merged.get("locator")
            return target, merged
        if any(k in raw for k in LOCATOR_DICT_KEYS):
            return raw, step
    if top_target is not None:
        return top_target, step
    return raw, step


def resolve_json_path(data: Any, expr: str) -> Tuple[bool, Any]:
    """Resolve a JSON-path expression ('$', '$.foo.bar', '$.items[0].id') against data."""
    if not isinstance(expr, str) or not expr.startswith("$"):
        return False, None
    if expr == "$":
        return True, data

    tail = expr[1:]
    pos = 0
    cur: Any = data
    for match in _JSON_PATH_TOKEN_RE.finditer(tail):
        if match.start() != pos:
            return False, None
        pos = match.end()
        key_tok, idx_tok = match.group(1), match.group(2)
        if key_tok is not None:
            if not isinstance(cur, dict) or key_tok not in cur:
                return False, None
            cur = cur[key_tok]
        elif idx_tok is not None:
            idx = int(idx_tok)
            if not isinstance(cur, (list, tuple)) or idx < 0 or idx >= len(cur):
                return False, None
            cur = cur[idx]
    if pos != len(tail):
        return False, None
    return True, cur


def validate_step(step: Any) -> str:
    """Validate step dict and return its canonical action name, or raise ValueError."""
    action = resolve_step_action(step)
    if not action:
        raise ValueError(
            f"Unknown or invalid webdev step: {step!r}. "
            "Use a valid action (goto, click, fill, scroll, wait_for, wait_for_user, assert_visible, screenshot, etc.) "
            "or CLI flags (--goto, --click, --fill, --screenshot)."
        )
    if action in ("goto", "navigate"):
        url = step.get("url") or step.get("goto") or step.get("navigate")
        if isinstance(url, dict):
            url = url.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError(f"Step '{action}' requires a non-empty URL string: {step!r}")
    elif action in ("click", "dblclick", "hover"):
        target, opts = _extract_target_and_opts(step, action)
        has_at = "at" in opts or (isinstance(target, dict) and "x" in target and "y" in target) or ("x" in step and "y" in step)
        if not target and not has_at:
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
    elif action in ("scroll", "scroll_into_view"):
        raw = step.get(action)
        if action == "scroll_into_view":
            target, _ = _extract_target_and_opts(step, action)
            if not target:
                raise ValueError(f"Step 'scroll_into_view' requires a target selector or locator: {step!r}")
        else:
            opts = raw if isinstance(raw, dict) and not any(k in raw for k in LOCATOR_DICT_KEYS) else step
            has_to = bool(opts.get("to") or (isinstance(raw, (str, dict)) and (isinstance(raw, str) or any(k in raw for k in LOCATOR_DICT_KEYS))))
            has_pos = opts.get("position") is not None
            has_delta = opts.get("delta_x") is not None or opts.get("delta_y") is not None
            if has_pos and str(opts.get("position")).lower() not in VALID_SCROLL_POSITIONS:
                raise ValueError(f"Invalid scroll position {opts.get('position')!r}; expected one of {sorted(VALID_SCROLL_POSITIONS)}")
            if not (has_to or has_pos or has_delta):
                raise ValueError(
                    f"Step 'scroll' requires 'to' (locator), 'position' ('top'|'bottom'), or 'delta_x'/'delta_y': {step!r}"
                )
    elif action == "wait_for":
        raw = step.get("wait_for")
        opts = raw if isinstance(raw, dict) and not any(k in raw for k in LOCATOR_DICT_KEYS) else step
        state = opts.get("state")
        if state is not None and str(state).lower() not in VALID_WAIT_STATES:
            raise ValueError(f"Invalid wait_for state {state!r}; expected one of {sorted(VALID_WAIT_STATES)}")
        load_state = opts.get("load_state")
        if load_state is not None and str(load_state).lower() not in VALID_LOAD_STATES:
            raise ValueError(f"Invalid wait_for load_state {load_state!r}; expected one of {sorted(VALID_LOAD_STATES)}")
    elif action in ("assert_visible", "assert_hidden", "assert_text"):
        target, opts = _extract_target_and_opts(step, action)
        if not target:
            raise ValueError(f"Step '{action}' requires a target selector or locator: {step!r}")
        if action == "assert_text" and opts.get("contains") is None and opts.get("exact") is None:
            raise ValueError(f"Step 'assert_text' requires 'contains' or 'exact': {step!r}")
    return action


def generate_synthetic_fixture(kind: str = "png", size_kb: int = 1, name: Optional[str] = None) -> str:
    """Generate a temporary synthetic fixture file of specified kind and approximate size."""
    filename = name or f"synthetic_{int(time.time())}.{kind}"
    tmp_path = os.path.join(tempfile.gettempdir(), filename)
    target_bytes = max(1, size_kb) * 1024

    if kind.lower() in ("png", "jpg", "jpeg"):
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


_HUD_INSTALL_JS = """
(cfg) => {
  const existing = document.getElementById('__along_webdev_hud__');
  if (existing && window.__along_user_state__ && !window.__along_user_state__.confirmed) {
    return true;
  }
  if (existing) existing.remove();

  window.__along_user_state__ = {
    confirmed: false,
    error: '',
    conditionMet: !cfg.hasUntilJs,
    errorUntil: 0,
  };

  const host = document.createElement('div');
  host.id = '__along_webdev_hud__';
  host.style.cssText = 'position:fixed;bottom:20px;right:20px;z-index:2147483647;max-width:380px;font-family:system-ui,-apple-system,sans-serif;';
  const shadow = host.attachShadow({ mode: 'open' });

  const card = document.createElement('div');
  card.style.cssText = [
    'background:rgba(15,23,42,0.96)',
    'color:#f8fafc',
    'border:1px solid #38bdf8',
    'border-radius:12px',
    'padding:14px 16px',
    'box-shadow:0 12px 32px rgba(0,0,0,0.55)',
    'backdrop-filter:blur(8px)',
  ].join(';');

  const badge = document.createElement('div');
  badge.textContent = 'ALONG WEBDEV - INTERACTIVE STEP';
  badge.style.cssText = 'font-size:10px;font-weight:700;letter-spacing:0.08em;color:#38bdf8;margin-bottom:6px;';

  const msg = document.createElement('div');
  msg.textContent = cfg.message || 'Perform the requested interaction on the page, then click Continue.';
  msg.style.cssText = 'font-size:13px;line-height:1.45;color:#e2e8f0;margin-bottom:10px;';

  const status = document.createElement('div');
  status.id = 'along-hud-status';
  status.style.cssText = 'font-size:11px;color:#94a3b8;margin-bottom:10px;min-height:15px;';

  const btn = document.createElement('button');
  btn.id = 'along-continue-btn';
  btn.type = 'button';
  btn.textContent = cfg.buttonLabel || 'Continue';
  btn.style.cssText = [
    'width:100%',
    'padding:8px 14px',
    'border:none',
    'border-radius:8px',
    'background:#0284c7',
    'color:#ffffff',
    'font-size:12px',
    'font-weight:600',
    'cursor:pointer',
  ].join(';');

  const checkCondition = () => {
    try {
      if (cfg.untilSelector) {
        const el = document.querySelector(cfg.untilSelector);
        if (!el) return false;
      }
      if (cfg.hasUntilJs) {
        return Boolean(window.__along_user_state__ && window.__along_user_state__.conditionMet);
      }
      return true;
    } catch (err) {
      return false;
    }
  };

  const refreshHint = () => {
    const now = Date.now();
    if (!cfg.hasUntilJs && !cfg.untilSelector) {
      status.textContent = 'Ready - click Continue when done.';
      status.style.color = '#34d399';
      return;
    }
    if (checkCondition()) {
      if (window.__along_user_state__) window.__along_user_state__.errorUntil = 0;
      status.textContent = 'Condition met - click Continue.';
      status.style.color = '#34d399';
    } else if (window.__along_user_state__ && window.__along_user_state__.errorUntil > now) {
      status.textContent = 'Please complete the requested action before continuing.';
      status.style.color = '#f87171';
    } else {
      status.textContent = 'Waiting for required interaction on page...';
      status.style.color = '#fbbf24';
    }
  };

  refreshHint();
  const timer = setInterval(refreshHint, 250);

  btn.addEventListener('click', () => {
    if (!checkCondition()) {
      if (window.__along_user_state__) {
        window.__along_user_state__.errorUntil = Date.now() + 2000;
      }
      status.textContent = 'Please complete the requested action before continuing.';
      status.style.color = '#f87171';
      return;
    }
    clearInterval(timer);
    window.__along_user_state__.confirmed = true;
  });

  card.appendChild(badge);
  card.appendChild(msg);
  card.appendChild(status);
  card.appendChild(btn);
  shadow.appendChild(card);
  (document.body || document.documentElement).appendChild(host);
  return true;
}
"""

_HUD_REMOVE_JS = """
() => {
  const el = document.getElementById('__along_webdev_hud__');
  if (el) el.remove();
}
"""


def _execute_wait_for_user(
    page: Any,
    step: Dict[str, Any],
    action: str,
    headed: bool,
    simulate: bool = False,
) -> Dict[str, Any]:
    """Execute interactive human-in-the-loop pause step via Shadow-DOM HUD (or stdin fallback)."""
    raw = step.get(action)
    opts = raw if isinstance(raw, dict) else step
    message = (
        raw if isinstance(raw, str)
        else str(opts.get("message") or opts.get("prompt") or "Complete the interaction in the browser and click Continue.")
    )
    button_label = str(opts.get("button_label") or "Continue")
    until_js = opts.get("until_js")
    until_selector = opts.get("until_selector") if isinstance(opts.get("until_selector"), str) else None
    timeout_ms = int(opts.get("timeout_ms") or 180000)
    simulate_js = opts.get("simulate_js")
    capture_js = opts.get("capture_js")
    mode = str(opts.get("mode") or "hud").lower()

    if simulate and not simulate_js:
        raise ValueError("Step 'wait_for_user' with --simulate requires 'simulate_js' in step definition.")

    if not headed and not simulate_js and mode != "stdin":
        raise WebdevNeedsInputError(
            "Step 'wait_for_user' requires --headed browser mode (or 'simulate_js' for automated tests); "
            "refusing to block an unattended headless run.",
            reason="wait_for_user",
            user_message=message,
        )

    if profiles.autonomous_from_env() and not simulate_js:
        raise WebdevNeedsInputError(
            "Step 'wait_for_user' requires interactive operator input and cannot block under "
            "ALONG_PROFILE=autonomous without 'simulate_js'.",
            reason="wait_for_user",
            user_message=message,
        )

    run_simulated = bool(simulate_js) and (simulate or not headed)

    is_hermetic = os.environ.get("ALONG_WEBDEV_HERMETIC") == "1"
    if is_hermetic:
        return {
            "action": "wait_for_user",
            "message": message,
            "resumed": True,
            "simulated": run_simulated,
            "ok": True,
        }

    if mode == "stdin" and not run_simulated:
        if not sys.stdin or not sys.stdin.isatty():
            raise WebdevNeedsInputError(
                "Step 'wait_for_user' with mode='stdin' requires an interactive TTY.",
                reason="wait_for_user",
                user_message=message,
            )
        print(f"\n[Along WebDev Interactive] {message}\nPress Enter to continue...", flush=True)
        sys.stdin.readline()
        captured = page.evaluate(capture_js) if capture_js and hasattr(page, "evaluate") else None
        return {"action": "wait_for_user", "message": message, "resumed": True, "captured": captured, "ok": True}

    hud_cfg = {
        "message": message,
        "buttonLabel": button_label,
        "hasUntilJs": bool(until_js),
        "untilSelector": until_selector,
    }

    def _sync_until_js() -> bool:
        """Evaluate until_js via CDP page.evaluate (CSP-safe) and sync conditionMet to HUD."""
        if not until_js:
            return True
        try:
            cond_ok = bool(page.evaluate(until_js))
        except step_execution_errors():
            cond_ok = False
        page.evaluate(
            "(ok) => { if (window.__along_user_state__) window.__along_user_state__.conditionMet = Boolean(ok); }",
            cond_ok,
        )
        return cond_ok

    try:
        page.evaluate(_HUD_INSTALL_JS, hud_cfg)

        if run_simulated:
            page.evaluate(simulate_js)
            _sync_until_js()
            clicked = page.evaluate(
                """() => {
                  const host = document.getElementById('__along_webdev_hud__');
                  const btn = host && host.shadowRoot && host.shadowRoot.getElementById('along-continue-btn');
                  if (btn) btn.click();
                  return Boolean(window.__along_user_state__ && window.__along_user_state__.confirmed);
                }"""
            )
            if not clicked:
                raise AssertionError(
                    f"Simulated user action did not satisfy wait_for_user condition: until_js={until_js!r}, until_selector={until_selector!r}"
                )
            captured = page.evaluate(capture_js) if capture_js else None
            return {
                "action": "wait_for_user",
                "message": message,
                "resumed": True,
                "simulated": True,
                "captured": captured,
                "ok": True,
            }

        deadline = time.monotonic() + max(0.1, timeout_ms / 1000.0)
        while time.monotonic() < deadline:
            # Re-ensure HUD exists in case user triggered a route reload
            confirmed = page.evaluate(
                """(cfg) => {
                  if (window.__along_user_state__ && window.__along_user_state__.confirmed) {
                    return true;
                  }
                  return false;
                }""",
                hud_cfg,
            )
            if confirmed:
                captured = page.evaluate(capture_js) if capture_js else None
                return {
                    "action": "wait_for_user",
                    "message": message,
                    "resumed": True,
                    "simulated": False,
                    "captured": captured,
                    "ok": True,
                }
            if not page.evaluate("() => Boolean(document.getElementById('__along_webdev_hud__'))"):
                page.evaluate(_HUD_INSTALL_JS, hud_cfg)
            _sync_until_js()
            if hasattr(page, "wait_for_timeout"):
                page.wait_for_timeout(150)
            else:
                time.sleep(0.15)

        raise TimeoutError(f"Timed out after {timeout_ms}ms waiting for user interaction: {message}")
    finally:
        try:
            page.evaluate(_HUD_REMOVE_JS)
        except step_execution_errors():
            pass


def execute_step(
    page: Any,
    step: Dict[str, Any],
    harvester: Optional[Any] = None,
    redactor: Optional[redact.Redactor] = None,
    test_credentials: Optional[Dict[str, str]] = None,
    headed: bool = False,
    simulate: bool = False,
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
                    allowed_values = set((test_credentials or {}).values())
                    if val not in allowed_values and not str(val).startswith("***"):
                        raise ValueError(
                            "Refusing to fill password field with literal password value. "
                            "Test credentials must come from declared test_credentials / .env (REQ-3)."
                        )
            except step_execution_errors() as exc:
                if "Refusing to fill" in str(exc):
                    raise

    if action in ("goto", "navigate"):
        raw_url = step.get("url") or step.get("goto") or step.get("navigate")
        wait_until = step.get("wait_until")
        if isinstance(raw_url, dict):
            wait_until = raw_url.get("wait_until", wait_until)
            url = raw_url.get("url")
        else:
            url = raw_url
        if wait_until:
            page.goto(url, wait_until=wait_until)
        else:
            page.goto(url)
        return {"action": "goto", "url": url, "ok": True}

    if action == "click":
        target, opts = _extract_target_and_opts(step, "click")
        if target is None and "at" in opts:
            at = opts["at"]
            page.mouse.click(float(at["x"]), float(at["y"]))
            return {"action": "click", "ok": True}
        if isinstance(target, dict) and not any(k in target for k in LOCATOR_DICT_KEYS):
            if "at" in target:
                at = target["at"]
                page.mouse.click(float(at["x"]), float(at["y"]))
                return {"action": "click", "ok": True}
            if "x" in target and "y" in target:
                page.mouse.click(float(target["x"]), float(target["y"]))
                return {"action": "click", "ok": True}
        loc = locators.resolve_playwright_locator(page, target)
        if "at" in opts:
            at = opts["at"]
            loc.click(position={"x": at["x"], "y": at["y"]})
        else:
            loc.click()
        return {"action": "click", "ok": True}

    if action == "dblclick":
        target, _ = _extract_target_and_opts(step, "dblclick")
        loc = locators.resolve_playwright_locator(page, target)
        loc.dblclick()
        return {"action": "dblclick", "ok": True}

    if action == "hover":
        target, _ = _extract_target_and_opts(step, "hover")
        loc = locators.resolve_playwright_locator(page, target)
        loc.hover()
        return {"action": "hover", "ok": True}

    if action == "fill":
        raw_spec = step.get("fill")
        if isinstance(raw_spec, dict) and ("locator" in raw_spec or "selector" in raw_spec) and ("text" in raw_spec or "value" in raw_spec or "value" in step):
            target = raw_spec.get("selector") or raw_spec.get("locator")
            val = raw_spec.get("value", raw_spec.get("text", step.get("value", "")))
        else:
            target = step.get("selector") or step.get("locator") or raw_spec
            val = step.get("value", "")
        loc = locators.resolve_playwright_locator(page, target)
        loc.fill(str(val))
        return {"action": "fill", "ok": True}

    if action == "type":
        raw_spec = step.get("type")
        if isinstance(raw_spec, dict) and ("locator" in raw_spec or "selector" in raw_spec) and ("text" in raw_spec or "value" in raw_spec or "value" in step):
            target = raw_spec.get("selector") or raw_spec.get("locator")
            val = raw_spec.get("value", raw_spec.get("text", step.get("value", "")))
            delay = float(raw_spec.get("delay", step.get("delay", 20)))
        else:
            target = step.get("selector") or step.get("locator") or raw_spec
            val = step.get("value", "")
            delay = float(step.get("delay", 20))
        loc = locators.resolve_playwright_locator(page, target)
        loc.type(str(val), delay=delay)
        return {"action": "type", "ok": True}

    if action == "press":
        raw_press = step.get("press")
        if isinstance(raw_press, dict):
            key = raw_press.get("key")
            repeat = int(raw_press.get("repeat", step.get("repeat", 1)))
            target = raw_press.get("selector") or raw_press.get("locator") or step.get("selector") or step.get("locator")
        else:
            key = step.get("key") or raw_press
            repeat = int(step.get("repeat", 1))
            target = step.get("selector") or step.get("locator")
        for _ in range(repeat):
            if target:
                loc = locators.resolve_playwright_locator(page, target)
                loc.press(key)
            else:
                page.keyboard.press(key)
        return {"action": "press", "key": key, "repeat": repeat, "ok": True}

    if action in ("scroll", "scroll_into_view"):
        raw = step.get(action)
        if action == "scroll_into_view":
            target, opts = _extract_target_and_opts(step, action)
            timeout_ms = int(opts.get("timeout_ms") or 5000)
            loc = locators.resolve_playwright_locator(page, target)
            if hasattr(loc, "scroll_into_view_if_needed"):
                loc.scroll_into_view_if_needed(timeout=timeout_ms)
            return {"action": "scroll", "mode": "into_view", "ok": True}

        if isinstance(raw, str):
            low = raw.strip().lower()
            if low in VALID_SCROLL_POSITIONS:
                page.evaluate("pos => window.scrollTo(0, pos === 'bottom' ? document.documentElement.scrollHeight : 0)", low)
                return {"action": "scroll", "mode": "position", "position": low, "ok": True}
            loc = locators.resolve_playwright_locator(page, raw)
            if hasattr(loc, "scroll_into_view_if_needed"):
                loc.scroll_into_view_if_needed(timeout=int(step.get("timeout_ms") or 5000))
            return {"action": "scroll", "mode": "into_view", "ok": True}

        if isinstance(raw, dict) and any(k in raw for k in LOCATOR_DICT_KEYS):
            loc = locators.resolve_playwright_locator(page, raw)
            if hasattr(loc, "scroll_into_view_if_needed"):
                loc.scroll_into_view_if_needed(timeout=int(step.get("timeout_ms") or 5000))
            return {"action": "scroll", "mode": "into_view", "ok": True}

        opts = raw if isinstance(raw, dict) else step
        timeout_ms = int(opts.get("timeout_ms") or step.get("timeout_ms") or 5000)
        to_spec = opts.get("to")
        pos_spec = opts.get("position")
        container = opts.get("selector") or opts.get("locator") or step.get("selector") or step.get("locator")

        if isinstance(to_spec, str) and to_spec.strip().lower() in VALID_SCROLL_POSITIONS and pos_spec is None:
            pos_spec = to_spec.strip().lower()
            to_spec = None

        if to_spec is not None:
            loc = locators.resolve_playwright_locator(page, to_spec)
            if hasattr(loc, "scroll_into_view_if_needed"):
                loc.scroll_into_view_if_needed(timeout=timeout_ms)
            return {"action": "scroll", "mode": "into_view", "ok": True}

        if pos_spec is not None:
            pos_norm = str(pos_spec).strip().lower()
            if container:
                loc = locators.resolve_playwright_locator(page, container)
                loc.evaluate(
                    "(el, pos) => { el.scrollTop = pos === 'bottom' ? el.scrollHeight : 0; }",
                    pos_norm,
                )
            else:
                page.evaluate(
                    "pos => { window.scrollTo(0, pos === 'bottom' ? document.documentElement.scrollHeight : 0); }",
                    pos_norm,
                )
            return {"action": "scroll", "mode": "position", "position": pos_norm, "ok": True}

        dx = float(opts.get("delta_x") or 0)
        dy = float(opts.get("delta_y") or 0)
        if container:
            loc = locators.resolve_playwright_locator(page, container)
            loc.evaluate("(el, d) => { el.scrollBy(d.x, d.y); }", {"x": dx, "y": dy})
        elif hasattr(page, "mouse") and hasattr(page.mouse, "wheel"):
            page.mouse.wheel(dx, dy)
        else:
            page.evaluate("([x, y]) => window.scrollBy(x, y)", [dx, dy])
        return {"action": "scroll", "mode": "delta", "delta_x": dx, "delta_y": dy, "ok": True}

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
        if isinstance(target, dict) and ("locator" in target or "selector" in target):
            spec_dict = target
            target = spec_dict.get("selector") or spec_dict.get("locator")
            gen = spec_dict.get("generate") or step.get("generate")
            explicit_file = spec_dict.get("file") or spec_dict.get("path") or step.get("file") or step.get("path")
        else:
            gen = step.get("generate")
            explicit_file = step.get("file") or step.get("path")
        loc = locators.resolve_playwright_locator(page, target)
        if gen:
            file_path = generate_synthetic_fixture(
                kind=gen.get("kind", "png"),
                size_kb=gen.get("size_kb", 1),
                name=gen.get("name"),
            )
        else:
            file_path = explicit_file
        loc.set_input_files(file_path)
        return {"action": "upload", "file": file_path, "ok": True}

    if action == "eval":
        raw_eval = step.get("eval")
        if isinstance(raw_eval, dict):
            expr = raw_eval.get("expr") or raw_eval.get("js")
            has_expect = "expect" in raw_eval or "expect" in step
            exp = raw_eval.get("expect") if "expect" in raw_eval else step.get("expect")
        else:
            expr = step.get("expr") if step.get("expr") is not None else raw_eval
            has_expect = "expect" in step
            exp = step.get("expect")
        res = page.evaluate(expr)
        if has_expect:
            if isinstance(exp, dict):
                for path_key, expected_val in exp.items():
                    if str(path_key).startswith("$"):
                        found, actual_val = resolve_json_path(res, str(path_key))
                        if not found:
                            raise AssertionError(
                                f"Eval assertion failed: path {path_key!r} not found in result {res!r}"
                            )
                        if actual_val != expected_val:
                            raise AssertionError(
                                f"Eval assertion failed at {path_key!r}: expected {expected_val!r}, got {actual_val!r}"
                            )
                    else:
                        if not isinstance(res, dict) or path_key not in res:
                            raise AssertionError(
                                f"Eval assertion failed: key {path_key!r} not found in result {res!r}"
                            )
                        if res[path_key] != expected_val:
                            raise AssertionError(
                                f"Eval assertion failed at {path_key!r}: expected {expected_val!r}, got {res[path_key]!r}"
                            )
            else:
                if res != exp:
                    raise AssertionError(f"Eval assertion failed: expected {exp!r}, got {res!r}")
        return {"action": "eval", "result": res, "ok": True}

    if action == "assert_visible":
        target, opts = _extract_target_and_opts(step, "assert_visible")
        timeout_ms = int(opts.get("timeout_ms") or step.get("timeout_ms") or 5000)
        loc = locators.resolve_playwright_locator(page, target)
        if hasattr(loc, "wait_for"):
            try:
                loc.wait_for(state="visible", timeout=timeout_ms)
            except step_execution_errors() as exc:
                raise AssertionError(
                    f"Element not visible within {timeout_ms}ms: {locators.describe_locator(target)}"
                ) from exc
        elif not loc.is_visible():
            raise AssertionError(f"Element not visible: {locators.describe_locator(target)}")
        return {"action": "assert_visible", "ok": True}

    if action == "assert_hidden":
        target, opts = _extract_target_and_opts(step, "assert_hidden")
        timeout_ms = int(opts.get("timeout_ms") or step.get("timeout_ms") or 5000)
        loc = locators.resolve_playwright_locator(page, target)
        if hasattr(loc, "wait_for"):
            try:
                loc.wait_for(state="hidden", timeout=timeout_ms)
            except step_execution_errors() as exc:
                raise AssertionError(
                    f"Element still visible after {timeout_ms}ms: {locators.describe_locator(target)}"
                ) from exc
        elif loc.is_visible():
            raise AssertionError(f"Element is unexpectedly visible: {locators.describe_locator(target)}")
        return {"action": "assert_hidden", "ok": True}

    if action == "assert_text":
        target, opts = _extract_target_and_opts(step, "assert_text")
        contains = opts.get("contains") if opts.get("contains") is not None else step.get("contains")
        exact = opts.get("exact") if opts.get("exact") is not None else step.get("exact")
        timeout_ms = int(opts.get("timeout_ms") or step.get("timeout_ms") or 5000)
        loc = locators.resolve_playwright_locator(page, target)
        is_hermetic = os.environ.get("ALONG_WEBDEV_HERMETIC") == "1"

        deadline = time.monotonic() + max(0.05, timeout_ms / 1000.0)
        last_text: Optional[str] = None
        last_err: Optional[BaseException] = None
        while True:
            try:
                last_text = loc.inner_text()
                ok_contains = contains is None or str(contains) in last_text
                ok_exact = exact is None or str(exact) == last_text
                if ok_contains and ok_exact:
                    return {"action": "assert_text", "ok": True}
            except step_execution_errors() as exc:
                last_err = exc

            if is_hermetic or time.monotonic() >= deadline:
                break
            if hasattr(page, "wait_for_timeout"):
                page.wait_for_timeout(100)
            else:
                time.sleep(0.05)

        if last_text is None and last_err is not None:
            raise AssertionError(
                f"Failed to read text from {locators.describe_locator(target)} within {timeout_ms}ms: {last_err}"
            ) from last_err
        if contains is not None and (last_text is None or str(contains) not in last_text):
            raise AssertionError(
                f"Text mismatch within {timeout_ms}ms: expected {contains!r} in {last_text!r}"
            )
        raise AssertionError(f"Text mismatch within {timeout_ms}ms: expected {exact!r}, got {last_text!r}")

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
        if isinstance(spec, str):
            s_clean = spec.strip()
            if s_clean.lower() == "network_idle":
                opts: Dict[str, Any] = {"network_idle": True}
            elif s_clean.lower() in VALID_LOAD_STATES:
                opts = {"load_state": s_clean.lower()}
            else:
                opts = {"selector": s_clean}
        elif isinstance(spec, (int, float)):
            opts = {"sleep_ms": int(spec)}
        elif isinstance(spec, dict) and any(k in spec for k in LOCATOR_DICT_KEYS):
            opts = {"locator": spec}
        elif isinstance(spec, dict):
            opts = dict(spec)
        else:
            opts = {}

        for k, v in step.items():
            if k not in ("action", "wait_for") and k not in opts:
                opts[k] = v

        timeout_ms = int(opts.get("timeout_ms") or 5000)

        # 1. SSE/WebSocket-safe network idle
        if opts.get("network_idle"):
            ni_spec = opts["network_idle"]
            idle_ms = int(opts.get("idle_ms") or (ni_spec.get("idle_ms") if isinstance(ni_spec, dict) else 0) or 500)
            ni_timeout = int(
                (ni_spec.get("timeout_ms") if isinstance(ni_spec, dict) else 0)
                or opts.get("timeout_ms")
                or 5000
            )
            ignore_pats = ni_spec.get("ignore") if isinstance(ni_spec, dict) else opts.get("ignore")
            if harvester and hasattr(harvester, "wait_for_network_idle"):
                info = harvester.wait_for_network_idle(
                    page,
                    idle_ms=idle_ms,
                    timeout_ms=ni_timeout,
                    ignore_patterns=ignore_pats,
                )
                return {"action": "wait_for", "mode": "network_idle", **info, "ok": True}
            if hasattr(page, "wait_for_load_state"):
                page.wait_for_load_state("domcontentloaded", timeout=ni_timeout)
            return {"action": "wait_for", "mode": "network_idle", "ok": True}

        # 2. Playwright document load state
        if opts.get("load_state"):
            lstate = str(opts["load_state"]).strip().lower()
            if hasattr(page, "wait_for_load_state"):
                page.wait_for_load_state(lstate, timeout=timeout_ms)
            return {"action": "wait_for", "mode": "load_state", "load_state": lstate, "ok": True}

        # 3. JS predicate polling with DOM access
        js_expr = opts.get("js") or opts.get("expr") or opts.get("function")
        if js_expr:
            polling = opts.get("polling_ms")
            if hasattr(page, "wait_for_function"):
                if polling is not None:
                    page.wait_for_function(js_expr, timeout=timeout_ms, polling=int(polling))
                else:
                    page.wait_for_function(js_expr, timeout=timeout_ms)
            else:
                res = page.evaluate(js_expr)
                if not res:
                    raise TimeoutError(f"JS condition returned falsy in simulated page: {js_expr!r}")
            return {"action": "wait_for", "mode": "js", "ok": True}

        # 4. DOM selector / locator polling with state
        selector = opts.get("selector") if opts.get("selector") is not None else opts.get("locator")
        if selector:
            wstate = str(opts.get("state") or "visible").strip().lower()
            loc = locators.resolve_playwright_locator(page, selector)
            if hasattr(loc, "wait_for"):
                loc.wait_for(state=wstate, timeout=timeout_ms)
            return {"action": "wait_for", "mode": "selector", "state": wstate, "ok": True}

        # 5. URL pattern
        url_pat = opts.get("url")
        if url_pat:
            if hasattr(page, "wait_for_url"):
                page.wait_for_url(url_pat, timeout=timeout_ms)
            return {"action": "wait_for", "mode": "url", "url": url_pat, "ok": True}

        # 6. Explicit delay fallback
        sleep_ms = int(opts.get("sleep_ms") or opts.get("timeout_ms") or 1000)
        if hasattr(page, "wait_for_timeout") and os.environ.get("ALONG_WEBDEV_HERMETIC") != "1":
            page.wait_for_timeout(sleep_ms)
        elif os.environ.get("ALONG_WEBDEV_HERMETIC") != "1":
            time.sleep(min(sleep_ms / 1000.0, 30.0))
        return {"action": "wait_for", "mode": "timeout", "timeout_ms": sleep_ms, "ok": True}

    if action in ("wait_for_user", "pause"):
        return _execute_wait_for_user(page, step, action=action, headed=headed, simulate=simulate)

    if action in ("viewport", "set_viewport"):
        vp_spec = step.get("viewport") or step.get("set_viewport") or step
        vp_opts = session.parse_viewport_spec(vp_spec)
        if vp_opts.get("viewport") and hasattr(page, "set_viewport_size"):
            page.set_viewport_size(vp_opts["viewport"])
        return {"action": "viewport", "viewport": vp_opts["viewport"], "ok": True}

    if action == "screenshot":
        spec = step.get("screenshot")
        out_path = None
        target_of = None
        if isinstance(spec, dict):
            out_path = spec.get("out") or spec.get("path")
            target_of = spec.get("of")
        elif isinstance(spec, str):
            out_path = spec
        if not out_path:
            out_path = step.get("out") or step.get("path") or "screenshot.png"
        abs_path = os.path.abspath(out_path)
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        if target_of:
            loc = locators.resolve_playwright_locator(page, target_of)
            if hasattr(loc, "screenshot"):
                loc.screenshot(path=abs_path)
            else:
                page.screenshot(path=abs_path)
        else:
            page.screenshot(path=abs_path)
        return {"action": "screenshot", "path": abs_path, "ok": True}

    raise ValueError(f"Unsupported webdev step action: {action!r}")
