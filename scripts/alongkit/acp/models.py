#!/usr/bin/env python3
"""
alongkit.acp.models - Optional validation helpers backed by the `acp` extra.

The core runtime path never requires `agent-client-protocol` or `pydantic`.
When the optional SDK is not installed, `validate_payload()` is a no-op.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

from typing import Any, Dict, Optional, Tuple


def _load_sdk_models() -> Dict[str, Any]:
    try:
        import acp  # type: ignore[import-not-found]
    except ImportError:
        return {}
    schema = getattr(acp, "schema", None)
    if schema is None:
        return {}
    mapping: Dict[str, Any] = {}
    for method, name in (
        ("initialize", "InitializeResponse"),
        ("session/new", "NewSessionResponse"),
        ("session/prompt", "PromptResponse"),
        ("session/update", "SessionNotification"),
        ("session/request_permission", "RequestPermissionRequest"),
    ):
        model_cls = getattr(schema, name, None)
        if model_cls is not None:
            mapping[method] = model_cls
    return mapping


def sdk_available() -> bool:
    """Return True when the optional `agent-client-protocol` package is importable."""
    try:
        import acp  # type: ignore[import-not-found]
    except ImportError:
        return False
    return acp is not None


def validate_payload(method: str, payload: Any) -> Optional[Tuple[bool, str]]:
    """Validate `payload` against the optional SDK model for `method` when installed.

    Returns None when the SDK is absent or has no model for `method`.
    """
    models = _load_sdk_models()
    model_cls = models.get(str(method))
    if model_cls is None:
        return None
    validator = getattr(model_cls, "model_validate", None)
    if not callable(validator):
        return None
    validator(payload)
    return (True, str(method))


__all__ = ["sdk_available", "validate_payload"]
