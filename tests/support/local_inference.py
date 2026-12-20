#!/usr/bin/env python3
"""Helper fixture for gating live local-inference tests on explicit opt-in."""

from __future__ import annotations

import os
import sys
import unittest
from typing import Optional

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SCRIPTS_DIR = os.path.join(_REPO_ROOT, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from alongkit import hostconfig, inference
from . import along_home


def require_local_inference(
    runtime: Optional[str] = None,
    endpoint_name: Optional[str] = None,
) -> inference.Endpoint:
    """Ensure the opt-in local inference endpoint is up and compatible with `runtime`.

    Raises `unittest.SkipTest` with a clear reason unless `ALONG_LIVE_INFERENCE=1` is set
    and the endpoint resolves, passes compatibility checks, and becomes healthy.
    """
    if os.environ.get("ALONG_LIVE_INFERENCE", "").strip() != "1":
        raise unittest.SkipTest("Live local inference tests disabled (set ALONG_LIVE_INFERENCE=1 to run).")

    with along_home.use_test_along_home():
        if runtime:
            rt_canon = inference.canonical_runtime_name(runtime)
            if rt_canon not in inference.RUNTIME_API_MAP:
                raise unittest.SkipTest(f"Runtime '{runtime}' has no custom endpoint support.")
            try:
                ep, _launch = inference.prepare_launch(runtime, endpoint_name, ensure_endpoint=True)
            except (hostconfig.HostConfigError, inference.InferenceNotConfigured) as exc:
                raise unittest.SkipTest(f"Local inference not configured: {exc}") from exc
            except inference.InferenceUnavailable as exc:
                raise unittest.SkipTest(f"Local inference endpoint unavailable: {exc}") from exc
            except inference.InferenceUnsupported as exc:
                raise unittest.SkipTest(f"Local inference unsupported for '{runtime}': {exc}") from exc
            return ep

        try:
            ep = inference.resolve(endpoint_name)
        except (hostconfig.HostConfigError, inference.InferenceNotConfigured) as exc:
            raise unittest.SkipTest(f"Local inference not configured: {exc}") from exc
        try:
            return inference.ensure(ep)
        except inference.InferenceUnavailable as exc:
            raise unittest.SkipTest(f"Local inference endpoint unavailable: {exc}") from exc


__all__ = ["require_local_inference"]
