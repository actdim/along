#!/usr/bin/env python3
"""alongkit.webdev.capture - CDP console harvesting, network request tracking, and noise filtering."""

from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, List, Optional

from . import redact

STREAMING_RESOURCE_TYPES = frozenset({"eventsource", "websocket", "media"})


class ConsoleMessage:
    """Captured browser console event."""

    def __init__(self, level: str, text: str, location: str = "", timestamp: Optional[float] = None):
        self.level = level
        self.text = text
        self.location = location
        self.timestamp = timestamp or time.time()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "text": self.text,
            "location": self.location,
            "timestamp": self.timestamp,
        }


class NetworkRecord:
    """Captured network request/response interaction."""

    def __init__(
        self,
        method: str,
        url: str,
        status: Optional[int] = None,
        headers: Optional[Dict[str, str]] = None,
        failure_text: Optional[str] = None,
        timing_ms: float = 0.0,
    ):
        self.method = method
        self.url = url
        self.status = status
        self.headers = headers or {}
        self.failure_text = failure_text
        self.timing_ms = timing_ms

    def to_dict(self) -> Dict[str, Any]:
        return {
            "method": self.method,
            "url": self.url,
            "status": self.status,
            "headers": self.headers,
            "failure": self.failure_text,
            "timing_ms": self.timing_ms,
        }


class DiagnosticsHarvester:
    """Hooks into Playwright page events to record console messages, network traffic, and in-flight idle state."""

    def __init__(
        self,
        redactor: Optional[redact.Redactor] = None,
        console_noise: Optional[List[str]] = None,
        network_noise: Optional[List[str]] = None,
    ):
        self.redactor = redactor or redact.Redactor()
        self.console_messages: List[ConsoleMessage] = []
        self.network_records: List[NetworkRecord] = []
        self.console_noise_re = [re.compile(pat) for pat in (console_noise or [])]
        self.network_noise_re = [re.compile(pat) for pat in (network_noise or [])]
        self._inflight_requests: Dict[int, str] = {}
        self._last_network_activity_monotonic: float = time.monotonic()

    def attach(self, page: Any) -> None:
        """Attach listeners to Playwright page."""
        if not hasattr(page, "on"):
            return
        page.on("console", self._handle_console)
        page.on("pageerror", self._handle_pageerror)
        page.on("request", self._handle_request)
        page.on("requestfinished", self._handle_requestfinished)
        page.on("response", self._handle_response)
        page.on("requestfailed", self._handle_requestfailed)

    def _is_streaming_or_noise_request(self, req: Any) -> bool:
        """Return True if request is a persistent stream (SSE/WebSocket) or matches configured network noise."""
        try:
            rtype = str(getattr(req, "resource_type", "") or "").lower()
            if rtype in STREAMING_RESOURCE_TYPES:
                return True
            raw_headers = getattr(req, "headers", None)
            if isinstance(raw_headers, dict):
                accept = str(raw_headers.get("accept") or raw_headers.get("Accept") or "").lower()
                if "text/event-stream" in accept:
                    return True
            url = str(getattr(req, "url", "") or "")
            if url and self.is_network_noise(url):
                return True
        except (AttributeError, TypeError, ValueError):
            return False
        return False

    def _handle_request(self, req: Any) -> None:
        try:
            if self._is_streaming_or_noise_request(req):
                return
            clean_url = self.redactor.redact_text(str(getattr(req, "url", "") or ""))
            self._inflight_requests[id(req)] = clean_url
            self._last_network_activity_monotonic = time.monotonic()
        except (AttributeError, TypeError, ValueError):
            pass

    def _handle_requestfinished(self, req: Any) -> None:
        if id(req) in self._inflight_requests:
            self._inflight_requests.pop(id(req), None)
            self._last_network_activity_monotonic = time.monotonic()

    def _handle_console(self, msg: Any) -> None:
        text = self.redactor.redact_text(msg.text)
        loc = f"{msg.location.get('url', '')}:{msg.location.get('lineNumber', '')}" if hasattr(msg, "location") else ""
        self.console_messages.append(ConsoleMessage(level=msg.type, text=text, location=loc))

    def _handle_pageerror(self, err: Any) -> None:
        err_msg = self.redactor.redact_text(str(err))
        self.console_messages.append(ConsoleMessage(level="error", text=f"Uncaught Exception: {err_msg}"))

    def _handle_response(self, resp: Any) -> None:
        try:
            req = resp.request
            if id(req) in self._inflight_requests and not self._is_streaming_or_noise_request(req):
                # Keep tracking until requestfinished if Playwright fires it, but mark activity timestamp.
                self._last_network_activity_monotonic = time.monotonic()
            headers = self.redactor.redact_headers(dict(resp.headers))
            clean_url = self.redactor.redact_text(resp.url)
            rec = NetworkRecord(
                method=req.method,
                url=clean_url,
                status=resp.status,
                headers=headers,
            )
            self.network_records.append(rec)
        except (AttributeError, KeyError, TypeError, ValueError):
            pass

    def _handle_requestfailed(self, req: Any) -> None:
        try:
            if id(req) in self._inflight_requests:
                self._inflight_requests.pop(id(req), None)
                self._last_network_activity_monotonic = time.monotonic()
            if self._is_streaming_or_noise_request(req):
                # Aborted SSE/WebSocket reconnects are not HTTP request failures unless non-streaming
                return
            failure = req.failure
            fail_text = failure if isinstance(failure, str) else getattr(failure, "error_text", "Failed")
            clean_url = self.redactor.redact_text(req.url)
            rec = NetworkRecord(
                method=req.method,
                url=clean_url,
                status=None,
                failure_text=fail_text,
            )
            self.network_records.append(rec)
        except (AttributeError, KeyError, TypeError, ValueError):
            pass

    def active_inflight_urls(self, ignore_patterns: Optional[List[str]] = None) -> List[str]:
        """Return list of currently in-flight non-streaming request URLs."""
        extra_re = [re.compile(pat) for pat in (ignore_patterns or [])]
        urls: List[str] = []
        for url in list(self._inflight_requests.values()):
            if self.is_network_noise(url):
                continue
            if any(pat.search(url) for pat in extra_re):
                continue
            urls.append(url)
        return urls

    def wait_for_network_idle(
        self,
        page: Any,
        idle_ms: int = 500,
        timeout_ms: int = 5000,
        ignore_patterns: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Wait until non-streaming in-flight requests drop to 0 for at least idle_ms."""
        is_hermetic = os.environ.get("ALONG_WEBDEV_HERMETIC") == "1"
        if is_hermetic and not self._inflight_requests:
            return {"inflight": 0, "elapsed_ms": 0.0}

        start = time.monotonic()
        deadline = start + max(0.05, timeout_ms / 1000.0)
        poll_slice_ms = max(15, min(50, idle_ms // 4 if idle_ms >= 60 else 20))
        idle_since: Optional[float] = None

        while True:
            now = time.monotonic()
            active = self.active_inflight_urls(ignore_patterns=ignore_patterns)
            if not active:
                if idle_since is None:
                    idle_since = max(self._last_network_activity_monotonic, start - (idle_ms / 1000.0))
                    # Require observing at least the quiet window from last recorded activity
                quiet_ms = (now - max(self._last_network_activity_monotonic, idle_since)) * 1000.0
                # If no network activity happened since before wait started, honour elapsed quiet window
                raw_quiet_ms = (now - self._last_network_activity_monotonic) * 1000.0
                if raw_quiet_ms >= idle_ms or quiet_ms >= idle_ms:
                    if hasattr(page, "evaluate") and not is_hermetic:
                        try:
                            page.evaluate("() => new Promise(r => requestAnimationFrame(() => r(true)))")
                        except (RuntimeError, TypeError, AttributeError):
                            pass
                    return {
                        "inflight": 0,
                        "elapsed_ms": round((time.monotonic() - start) * 1000.0, 1),
                    }
            else:
                idle_since = None

            if now >= deadline:
                raise TimeoutError(
                    f"Network did not reach idle ({idle_ms}ms quiet) within {timeout_ms}ms; "
                    f"in-flight requests ({len(active)}): {active[:5]}"
                )

            if hasattr(page, "wait_for_timeout") and not is_hermetic:
                page.wait_for_timeout(poll_slice_ms)
            else:
                time.sleep(poll_slice_ms / 1000.0)

    def is_console_noise(self, text: str) -> bool:
        """Return True if console message matches configured noise patterns."""
        return any(pat.search(text) for pat in self.console_noise_re)

    def is_network_noise(self, url: str) -> bool:
        """Return True if network URL matches configured noise patterns."""
        return any(pat.search(url) for pat in self.network_noise_re)

    def filtered_console_errors(self) -> List[ConsoleMessage]:
        """Return console errors and uncaught exceptions that are not filtered by noise."""
        return [
            m for m in self.console_messages
            if m.level == "error" and not self.is_console_noise(m.text)
        ]

    def filtered_failed_requests(self) -> List[NetworkRecord]:
        """Return 4xx/5xx responses and request failures that are not filtered by noise."""
        failed: List[NetworkRecord] = []
        for r in self.network_records:
            if self.is_network_noise(r.url):
                continue
            if r.failure_text:
                failed.append(r)
            elif r.status is not None and r.status >= 400:
                failed.append(r)
        return failed
