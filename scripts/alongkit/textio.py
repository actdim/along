#!/usr/bin/env python3
"""
alongkit.textio - Strict text reads and atomic, line-ending-preserving writes.

Rules this module enforces, because engines here perform read-modify-write over
files a user owns:

- Never read with `errors="ignore"` before rewriting. Dropping undecodable bytes
  and then overwriting the file destroys content silently.
- Preserve the line endings a file already uses. `.gitattributes` declares CRLF for
  `.ps1` and `.bat`; a tool that normalizes to LF as a side effect fights the
  repository configuration and produces diff churn.
- Write atomically (temp file plus replace) so an interrupted run cannot truncate
  a file it was only supposed to edit.
"""


from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )


import contextlib
import os
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Iterator, Optional, Set, Tuple

BOM = "\ufeff"
UTF8_BOM: bytes = b"\xef\xbb\xbf"

#: Extensions that .gitattributes declares `eol=crlf`.  Everything else is LF.
#: Keep in sync with the repository's .gitattributes (which lists *.ps1 and *.bat
#: as the only CRLF extensions).  A full .gitattributes parser is overkill here.
_CRLF_EXTENSIONS: frozenset = frozenset({".ps1", ".bat"})


def newline_for_path(path: str) -> str:
    """Return the line ending declared by .gitattributes for *path*'s extension.

    Returns ``"\\r\\n"`` for ``.ps1`` and ``.bat``, ``"\\n"`` for everything else.
    """
    _, ext = os.path.splitext(path)
    return "\r\n" if ext.lower() in _CRLF_EXTENSIONS else "\n"


def has_utf8_bom(path: str) -> bool:
    """Return True when path begins with a UTF-8 byte order mark (EF BB BF)."""
    try:
        with open(path, "rb") as handle:
            return handle.read(3) == UTF8_BOM
    except OSError:
        return False


class DecodeSkipped(UnicodeDecodeError):
    """A file is not valid UTF-8 and must be skipped rather than rewritten."""


@dataclass(frozen=True)
class TextFile:
    """A decoded text file plus the byte-level facts needed to rewrite it faithfully."""

    path: str
    text: str
    newline: str
    had_bom: bool

    @property
    def text_without_bom(self) -> str:
        return self.text[1:] if self.text.startswith(BOM) else self.text


def detect_newline(text: str) -> str:
    """Dominant line ending of `text`; LF when the text has none."""
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf and crlf >= lf and crlf >= cr:
        return "\r\n"
    if cr and cr > lf:
        return "\r"
    return "\n"


def read_text(path: str, *, strict: bool = True) -> str:
    """Read a UTF-8 text file with line endings preserved verbatim.

    Raises UnicodeDecodeError when the file is not valid UTF-8 and `strict` is set.
    Pass `strict=False` only for read-only inspection that must not fail; never
    before a rewrite.
    """
    errors = "strict" if strict else "replace"
    with open(path, "r", encoding="utf-8", errors=errors, newline="") as handle:
        return handle.read()


def read_text_file(path: str) -> TextFile:
    """Read a file and capture its BOM and line-ending facts for a faithful rewrite."""
    raw = read_text(path, strict=True)
    return TextFile(path=path, text=raw, newline=detect_newline(raw),
                    had_bom=raw.startswith(BOM))


def write_text(path: str, text: str, *, newline: Optional[str] = None,
               atomic: bool = True) -> None:
    """Write `text` to `path` as UTF-8 without BOM.

    `newline=None` writes the string byte for byte, which is what a caller that
    already preserved the original line endings wants. Passing an explicit newline
    translates "\n" to it.
    """
    if newline is None:
        body = text
    else:
        body = text.replace("\r\n", "\n")
        if newline != "\n":
            body = body.replace("\n", newline)
    data = body.encode("utf-8")
    max_attempts = 5
    for attempt in range(max_attempts):
        try:
            if not atomic:
                with open(path, "wb") as handle:
                    handle.write(data)
                return

            directory = os.path.dirname(os.path.abspath(path)) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".along-tmp-",
                                            suffix=os.path.basename(path))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(tmp_path, path)
                return
            except BaseException:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError as exc:
            # On Windows, transient file locks by IDEs/antivirus raise Errno 13 (EACCES) or 22 (EINVAL)
            is_transient = getattr(exc, "errno", None) in (13, 22) or isinstance(exc, PermissionError)
            if is_transient and attempt < max_attempts - 1:
                time.sleep(0.05 * (2 ** attempt))
            else:
                raise



def update_text_file(path: str, transform) -> Tuple[bool, str]:
    """Read, transform, and rewrite only when the content actually changed.

    Returns `(changed, new_text)`. Line endings and the absence of a BOM are the
    caller's responsibility inside `transform`; nothing is normalized here.
    """
    original = read_text(path, strict=True)
    updated = transform(original)
    if updated == original:
        return False, original
    write_text(path, updated)
    return True, updated


_LOCK_POLL_SECONDS = 0.02
_lock_local = threading.local()


def _held_locks() -> Set[str]:
    held = getattr(_lock_local, "held", None)
    if held is None:
        held = set()
        _lock_local.held = held
    return held


@contextlib.contextmanager
def file_lock(path: str, timeout: float = 5.0, stale_after: float = 30.0) -> Iterator[None]:
    """Hold an exclusive cross-process lock file at `path` (created with O_EXCL).

    - Re-entrant within one thread: a nested acquire of the same path is a no-op.
    - A lock file older than `stale_after` seconds (mtime) was left by a process that died
      inside the critical section; it is removed and acquisition retried.
    - On `timeout` seconds without acquiring, raises `TimeoutError` (never proceeds unlocked).
    - Release removes the file only if it still carries this holder's token, so a lock
      that was reclaimed as stale is never deleted out from under its new owner.
    """
    key = os.path.abspath(path)
    held = _held_locks()
    if key in held:
        yield
        return
    os.makedirs(os.path.dirname(key), exist_ok=True)
    token = f"{os.getpid()}:{uuid.uuid4().hex}"
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(key) > stale_after:
                    # Rename first so only one waiter reclaims the stale file.
                    reclaimed = f"{key}.stale-{uuid.uuid4().hex}"
                    os.replace(key, reclaimed)
                    with contextlib.suppress(OSError):
                        os.remove(reclaimed)
                    continue
            except FileNotFoundError:
                continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Lock {key} is held by another process (waited {timeout:.1f}s)")
            time.sleep(_LOCK_POLL_SECONDS)
    try:
        os.write(fd, token.encode("ascii"))
    finally:
        os.close(fd)
    held.add(key)
    try:
        yield
    finally:
        held.discard(key)
        # A release failure leaves a lock that stale detection recovers; it must not mask
        # the critical section's own outcome.
        with contextlib.suppress(OSError):
            with open(key, "r", encoding="ascii", errors="replace") as handle:
                owner = handle.read()
            if owner == token:
                os.remove(key)
