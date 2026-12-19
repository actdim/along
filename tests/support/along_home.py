#!/usr/bin/env python3
"""Helpers for seeding isolated temp copies of repo-tracked tests/along-home/."""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from typing import Iterator, List
import urllib.parse

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SCRIPTS_DIR = os.path.join(_REPO_ROOT, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from alongkit import hostconfig, inference, testenv

TEST_ALONG_HOME = os.path.join(_REPO_ROOT, "tests", "along-home")


def source_dir() -> str:
    """Return ALONG_TEST_HOME_SRC when set, else the repo-tracked tests/along-home/."""
    override = os.environ.get("ALONG_TEST_HOME_SRC", "").strip()
    return override if override else TEST_ALONG_HOME


@contextlib.contextmanager
def use_test_along_home() -> Iterator[str]:
    """Seed a temp ALONG_HOME from source_dir(), patch ALONG_HOME, and restore on exit."""
    run_root = (os.environ.get(testenv.RUN_ROOT_ENV) or "").strip()
    if run_root and os.path.isdir(run_root):
        home = tempfile.mkdtemp(prefix="live-home-", dir=run_root)
        owns_dir = False
    else:
        home = tempfile.mkdtemp(prefix="along-live-home-")
        owns_dir = True

    prev_set = "ALONG_HOME" in os.environ
    prev_val = os.environ.get("ALONG_HOME")
    try:
        testenv.seed_home(home, source_dir())
        os.environ["ALONG_HOME"] = home
        hostconfig.clear_cache()
        yield home
    finally:
        if prev_set and prev_val is not None:
            os.environ["ALONG_HOME"] = prev_val
        else:
            os.environ.pop("ALONG_HOME", None)
        hostconfig.clear_cache()
        if owns_dir:
            testenv.rmtree_robust(home)


def docker_run_args(endpoint: inference.Endpoint) -> List[str]:
    """Return docker run flags exposing test config:ro, optional --env-file, and host:port egress."""
    src = source_dir()
    parts = urllib.parse.urlsplit(endpoint.base_url)
    host = parts.hostname
    if not host:
        raise ValueError(
            f"Inference endpoint '{endpoint.name}' base_url lacks host: {endpoint.base_url!r}"
        )
    if parts.port is not None:
        port = parts.port
    elif parts.scheme.lower() == "https":
        port = 443
    else:
        port = 80
    egress = f"{host}:{port}"

    config_path = os.path.abspath(os.path.join(src, "config.yaml"))
    args = [
        "--add-host=host.docker.internal:host-gateway",
        "-v", f"{config_path}:/home/along/.along/config.yaml:ro",
    ]
    dotenv_path = os.path.abspath(os.path.join(src, ".env"))
    if os.path.isfile(dotenv_path):
        args.extend(["--env-file", dotenv_path])
    args.extend([
        "-e", "ALONG_TEST_ENDPOINT=docker-local",
        "-e", f"ALONG_EXTRA_EGRESS={egress}",
    ])
    return args


__all__ = [
    "TEST_ALONG_HOME",
    "docker_run_args",
    "source_dir",
    "use_test_along_home",
]
