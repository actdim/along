#!/usr/bin/env python3
"""
alongkit.telegram - Centralized Telegram client, settings resolution, and dispatch helpers.

Consolidates Telegram configuration resolution, sendMessage dispatch, and Bot API error
handling used by the runner daemon and feedback diagnostics.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along doctor   (or: python scripts/along_exec.py doctor)"
    )

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union
import urllib.error
import urllib.parse
import urllib.request

from . import repo
from .telemetry.redactor import Redactor

API_BASE: str = "https://api.telegram.org"
MAX_MESSAGE_CHARS: int = 4000
ALLOWED_UPDATES: Tuple[str, ...] = ("message", "callback_query")
TOKEN_ENV_VARS: Tuple[str, ...] = ("TELEGRAM_BOT_TOKEN", "ALONG_TELEGRAM_BOT_TOKEN")
CHAT_ENV_VARS: Tuple[str, ...] = ("TELEGRAM_CHAT_ID", "ALONG_TELEGRAM_CHAT_ID")


class TelegramAuthError(RuntimeError):
    """The Bot API rejected the token (HTTP 401/404); retrying cannot help."""


class TelegramConflictError(RuntimeError):
    """Another getUpdates consumer or webhook holds the bot token (HTTP 409)."""


class TelegramRateLimitError(RuntimeError):
    """The Bot API rate-limited getUpdates (HTTP 429); carries retry_after."""

    def __init__(self, message: str, retry_after: Optional[float] = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


@dataclass
class TelegramSettings:
    """Resolved Telegram credentials and operational state."""

    bot_token: str = ""
    chat_ids: List[str] = field(default_factory=list)
    enabled: bool = False
    _primary_chat_id: str = ""

    @property
    def primary_chat_id(self) -> str:
        """The first id from the highest-precedence source that set any."""
        if self._primary_chat_id:
            return self._primary_chat_id
        return self.chat_ids[0] if self.chat_ids else ""


def settings_from_sections(
    sections: Sequence[Mapping[str, Any]],
    environ: Optional[Mapping[str, str]] = None,
) -> TelegramSettings:
    """Pure configuration resolver combining sections (in rising precedence) and environment."""
    env = os.environ if environ is None else environ
    bot_token = ""
    chat_ids: List[str] = []
    enabled = False
    primary_chat_id = ""

    for sec in sections:
        if not isinstance(sec, (dict, Mapping)):
            continue
        tok = sec.get("bot_token")
        if tok and str(tok).strip():
            bot_token = str(tok).strip()

        raw_cids: List[str] = []
        if sec.get("chat_id"):
            raw_cids.append(str(sec["chat_id"]).strip())
        if sec.get("chat_ids") and isinstance(sec["chat_ids"], (list, tuple)):
            for cid in sec["chat_ids"]:
                raw_cids.append(str(cid).strip())

        valid_cids = [c for c in raw_cids if c]
        if valid_cids:
            primary_chat_id = valid_cids[0]
            for cid in valid_cids:
                if cid not in chat_ids:
                    chat_ids.append(cid)

        if sec.get("enabled") is not None:
            enabled = bool(sec.get("enabled"))

    # Environment overrides (authoritative)
    env_token = ""
    for var in TOKEN_ENV_VARS:
        val = env.get(var)
        if val and val.strip():
            env_token = val.strip()
            break
    if env_token:
        bot_token = env_token
        enabled = True

    env_chats: List[str] = []
    for var in CHAT_ENV_VARS:
        val = env.get(var)
        if val and val.strip():
            for part in val.split(","):
                clean = part.strip()
                if clean:
                    env_chats.append(clean)
            break

    if env_chats:
        primary_chat_id = env_chats[0]
        for cid in env_chats:
            if cid not in chat_ids:
                chat_ids.append(cid)
        enabled = True

    return TelegramSettings(
        bot_token=bot_token,
        chat_ids=chat_ids,
        enabled=enabled,
        _primary_chat_id=primary_chat_id,
    )


def resolve_settings(
    repo_root: Optional[str] = None,
    environ: Optional[Mapping[str, str]] = None,
    global_config: Optional[Any] = None,
) -> TelegramSettings:
    """Resolve Telegram settings from `HostConfig`, local repo config, and environment."""
    from . import hostconfig

    sections: List[Dict[str, Any]] = []

    hcfg = global_config
    if hcfg is None:
        try:
            hcfg = hostconfig.load_host_config(environ=environ)
        except (hostconfig.HostConfigError, OSError, ValueError):
            hcfg = None

    if hcfg is not None:
        feedback_blk = getattr(hcfg, "feedback", None)
        if isinstance(feedback_blk, Mapping):
            t_sec = feedback_blk.get("transports", {}).get("telegram")
            if isinstance(t_sec, Mapping):
                sections.append(dict(t_sec))
        elif isinstance(hcfg, Mapping):
            fb = hcfg.get("feedback")
            tr = fb.get("transports") if isinstance(fb, Mapping) else hcfg.get("transports")
            if isinstance(tr, Mapping) and isinstance(tr.get("telegram"), Mapping):
                sections.append(dict(tr["telegram"]))

    if repo_root:
        from . import repoconfig
        try:
            rcfg = repoconfig.load_repo_config(repo_root, environ=environ)
            fb_tr = rcfg.feedback.get("transports") if isinstance(rcfg.feedback, Mapping) else None
            t_sec = fb_tr.get("telegram") if isinstance(fb_tr, Mapping) else None
            if isinstance(t_sec, Mapping):
                sections.append(dict(t_sec))
        except (repoconfig.RepoConfigError, OSError, ValueError, TypeError):
            pass

    return settings_from_sections(sections, environ=environ)


def _parse_retry_after(raw_body: str) -> Optional[float]:
    """Extract `parameters.retry_after` from a Telegram HTTP 429 JSON body."""
    try:
        data = json.loads(raw_body)
        ra = data.get("parameters", {}).get("retry_after")
        if ra is not None:
            val = float(ra)
            return int(val) if val.is_integer() else val
    except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
        pass
    return None


def send_message_ex(
    bot_token: str,
    chat_id: Union[int, str],
    text: str,
    *,
    reply_markup: Optional[Mapping[str, Any]] = None,
    base_url: str = API_BASE,
    timeout: float = 10.0,
) -> Tuple[bool, str, Optional[int]]:
    """Send a Telegram message and return `(success, detail, message_id)`."""
    token = bot_token.strip()
    cid = str(chat_id).strip()
    if not token or not cid:
        return False, "Telegram credentials missing.", None

    msg = text[:MAX_MESSAGE_CHARS]
    url = f"{base_url.rstrip('/')}/bot{token}/sendMessage"
    payload: Dict[str, Any] = {
        "chat_id": cid,
        "text": msg,
    }
    if reply_markup is not None:
        payload["reply_markup"] = dict(reply_markup)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Along/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                raw = resp.read()
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
                if isinstance(parsed, dict) and parsed.get("ok"):
                    result = parsed.get("result")
                    msg_id: Optional[int] = None
                    if isinstance(result, dict) and isinstance(result.get("message_id"), int):
                        msg_id = int(result["message_id"])
                    return True, "Successfully dispatched message.", msg_id
                return False, "Telegram API returned ok: false", None
            return False, f"Telegram API returned status {resp.status}.", None
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raw_body = ""
            try:
                raw_body = exc.read().decode("utf-8", errors="replace")
            except (OSError, AttributeError):
                pass
            retry_after = _parse_retry_after(raw_body)
            ra_str = f", retry_after={retry_after}" if retry_after is not None else ""
            raise TelegramRateLimitError(
                f"sendMessage rate limited (HTTP 429{ra_str})",
                retry_after=retry_after,
            ) from None
        return False, f"HTTP {exc.code}", None
    except urllib.error.URLError as exc:
        return False, f"Network error: {exc.reason}", None
    except (OSError, ValueError, TypeError, TimeoutError) as exc:
        return False, f"Network error: {exc}", None


def send_message(
    bot_token: str,
    chat_id: Union[int, str],
    text: str,
    *,
    base_url: str = API_BASE,
    timeout: float = 10.0,
) -> Tuple[bool, str]:
    """Send a plain text message to the specified Telegram chat.

    Returns (success: bool, detail: str). On failure detail describes the error
    without exposing the bot token.
    """
    try:
        ok, detail, _ = send_message_ex(bot_token, chat_id, text, base_url=base_url, timeout=timeout)
        return ok, detail
    except TelegramRateLimitError as exc:
        return False, str(exc)


def edit_message_text(
    bot_token: str,
    chat_id: Union[int, str],
    message_id: Union[int, str],
    text: str,
    *,
    reply_markup: Optional[Mapping[str, Any]] = None,
    base_url: str = API_BASE,
    timeout: float = 10.0,
) -> Tuple[bool, str]:
    """Edit an existing Telegram message in place via `editMessageText`.

    Treats Telegram `400 Bad Request: message is not modified` as a benign success.
    Raises `TelegramAuthError` on 401/404 and `TelegramRateLimitError` on 429.
    """
    token = bot_token.strip()
    cid = str(chat_id).strip()
    if not token or not cid or message_id is None:
        return False, "Telegram credentials or message_id missing."

    msg = text[:MAX_MESSAGE_CHARS]
    url = f"{base_url.rstrip('/')}/bot{token}/editMessageText"
    payload: Dict[str, Any] = {
        "chat_id": cid,
        "message_id": int(message_id),
        "text": msg,
    }
    if reply_markup is not None:
        payload["reply_markup"] = dict(reply_markup)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Along/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                raw = resp.read()
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
                if isinstance(parsed, dict) and parsed.get("ok"):
                    return True, "Successfully edited message."
                return False, "Telegram API returned ok: false"
            return False, f"Telegram API returned status {resp.status}."
    except urllib.error.HTTPError as exc:
        raw_body = ""
        try:
            raw_body = exc.read().decode("utf-8", errors="replace")
        except (OSError, AttributeError):
            pass
        if exc.code in (401, 404):
            raise TelegramAuthError(f"editMessageText rejected bot token (HTTP {exc.code})") from None
        if exc.code == 400 and "message is not modified" in raw_body.lower():
            return True, "Message unchanged."
        if exc.code == 429:
            retry_after = _parse_retry_after(raw_body)
            ra_str = f", retry_after={retry_after}" if retry_after is not None else ""
            raise TelegramRateLimitError(
                f"editMessageText rate limited (HTTP 429{ra_str})",
                retry_after=retry_after,
            ) from None
        return False, f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return False, f"Network error: {exc.reason}"
    except (OSError, ValueError, TypeError, TimeoutError) as exc:
        return False, f"Network error: {exc}"


def answer_callback_query(
    bot_token: str,
    callback_query_id: str,
    text: Optional[str] = None,
    *,
    show_alert: bool = False,
    base_url: str = API_BASE,
    timeout: float = 10.0,
) -> Tuple[bool, str]:
    """Acknowledge a Telegram callback query via `answerCallbackQuery`.

    Never raises; returns `(success, detail)` with the bot token excluded from `detail`.
    """
    token = (bot_token or "").strip()
    cqid = str(callback_query_id or "").strip()
    if not token or not cqid:
        return False, "Telegram credentials or callback_query_id missing."

    url = f"{base_url.rstrip('/')}/bot{token}/answerCallbackQuery"
    payload: Dict[str, Any] = {
        "callback_query_id": cqid,
        "show_alert": bool(show_alert),
    }
    if text:
        payload["text"] = str(text)[:200]
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Along/1.0",
        },
    )

    def _safe_detail(msg: str) -> str:
        return msg.replace(token, "[REDACTED_TOKEN]") if token and token in msg else msg

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                raw = resp.read()
                parsed = json.loads(raw.decode("utf-8")) if raw else {}
                if isinstance(parsed, dict) and parsed.get("ok"):
                    return True, "Callback query answered."
                return False, "Telegram API returned ok: false"
            return False, f"Telegram API returned status {resp.status}."
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return False, "rate limited"
        return False, f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return False, _safe_detail(f"Network error: {exc.reason}")
    except (OSError, ValueError, TypeError, TimeoutError) as exc:
        return False, _safe_detail(f"Network error: {exc}")


class TelegramClient:
    """Standard library HTTP client for Telegram Bot API."""

    def __init__(self, bot_token: str, base_url: str = API_BASE) -> None:
        self.bot_token = bot_token.strip()
        self.raw_base_url = base_url.rstrip("/")
        self.base_url = f"{self.raw_base_url}/bot{self.bot_token}"
        self.last_message_id: Optional[int] = None

    def get_updates(
        self,
        offset: Optional[int] = None,
        limit: int = 100,
        timeout: int = 20,
    ) -> List[Dict[str, Any]]:
        """Fetch incoming updates using long polling."""
        params: Dict[str, Any] = {
            "timeout": timeout,
            "limit": limit,
            "allowed_updates": json.dumps(list(ALLOWED_UPDATES)),
        }
        if offset is not None:
            params["offset"] = offset

        query = urllib.parse.urlencode(params)
        url = f"{self.base_url}/getUpdates?{query}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Along-Runner-Daemon/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout + 15) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("ok"):
                        res = data.get("result", [])
                        return res if isinstance(res, list) else []
        except urllib.error.HTTPError as exc:
            # The URL holds the token: report the status only.
            if exc.code in (401, 404):
                raise TelegramAuthError(f"getUpdates rejected the bot token (HTTP {exc.code})") from None
            if exc.code == 409:
                raise TelegramConflictError(
                    "getUpdates HTTP 409: another consumer uses this bot token (another daemon or a webhook)"
                ) from None
            if exc.code == 429:
                retry_after: Optional[float] = None
                try:
                    raw_body = exc.read().decode("utf-8")
                    data = json.loads(raw_body)
                    ra = data.get("parameters", {}).get("retry_after")
                    if ra is not None:
                        val = float(ra)
                        retry_after = int(val) if val.is_integer() else val
                except (OSError, ValueError, TypeError, AttributeError):
                    pass
                ra_str = f", retry_after={retry_after}" if retry_after is not None else ""
                raise TelegramRateLimitError(
                    f"getUpdates rate limited (HTTP 429{ra_str})",
                    retry_after=retry_after,
                ) from None
            raise RuntimeError(f"getUpdates HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError, ValueError, TypeError, TimeoutError) as exc:
            raise RuntimeError(f"getUpdates network error: {exc}") from exc
        return []

    def send_message(
        self,
        chat_id: Union[int, str],
        text: str,
        reply_markup: Optional[Mapping[str, Any]] = None,
    ) -> Union[int, bool]:
        """Send a message to Telegram; return integer `message_id` when available, else True/False."""
        try:
            ok, _detail, msg_id = send_message_ex(
                self.bot_token,
                chat_id,
                text,
                reply_markup=reply_markup,
                base_url=self.raw_base_url,
                timeout=10.0,
            )
        except TelegramRateLimitError:
            return False
        if ok:
            self.last_message_id = msg_id
            return msg_id if msg_id is not None else True
        return False

    def edit_message_text(
        self,
        chat_id: Union[int, str],
        message_id: Union[int, str],
        text: str,
        reply_markup: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """Edit an existing Telegram message in place."""
        return edit_message_text(
            self.bot_token,
            chat_id,
            message_id,
            text,
            reply_markup=reply_markup,
            base_url=self.raw_base_url,
            timeout=10.0,
        )

    def answer_callback_query(
        self,
        callback_query_id: str,
        text: Optional[str] = None,
        show_alert: bool = False,
    ) -> bool:
        """Acknowledge a callback query and return whether the API call succeeded."""
        ok, _detail = answer_callback_query(
            self.bot_token,
            callback_query_id,
            text=text,
            show_alert=show_alert,
            base_url=self.raw_base_url,
            timeout=10.0,
        )
        return ok


# ---------------------------------------------------------------------------
# Operational Chat Gateway & Live Status Cards
# ---------------------------------------------------------------------------

DEFAULT_CARD_MIN_EDIT_INTERVAL: float = 1.5

_STAGE_BADGES: Dict[str, str] = {
    "pending": "[..]",
    "running": "[>>]",
    "retry": "[RETRY]",
    "passed": "[OK]",
    "completed": "[OK]",
    "skipped": "[SKIP]",
    "needs-input": "[WAIT]",
    "failed": "[FAIL]",
    "timeout": "[TIME]",
    "dry-run": "[DRY]",
}


def _format_utc_clock(value: Any, *, with_seconds: bool = False) -> str:
    """Format an ISO timestamp as `HH:MM` or `HH:MM:SS` in UTC, or empty string."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.strftime("%H:%M:%S" if with_seconds else "%H:%M")


class OperationalChatGateway:
    """Abstract chat gateway contract for live run cards and operator notifications."""

    def send_or_update_run_card(
        self,
        run_record: Dict[str, Any],
        events: Optional[Sequence[Mapping[str, Any]]] = None,
        *,
        force: bool = False,
        reply_markup: Optional[Mapping[str, Any]] = None,
        interactions: Optional[Mapping[str, Any]] = None,
    ) -> Optional[Union[int, str]]:
        """Render and send or update a single Live Status Card for `run_record`."""
        raise NotImplementedError

    def notify_text(
        self,
        chat_id: Union[int, str],
        text: str,
        *,
        reply_markup: Optional[Mapping[str, Any]] = None,
    ) -> Optional[Union[int, str, bool]]:
        """Send a redacted plain text notification."""
        raise NotImplementedError


@dataclass
class _CardCacheEntry:
    message_id: Optional[int] = None
    last_hash: str = ""
    last_sent_mono: float = 0.0
    rate_limited_until: float = 0.0
    non_editable: bool = False


class TelegramChatGateway(OperationalChatGateway):
    """Telegram Live Status Card renderer with throttling, hash dedup, 429 backoff, and secret redaction."""

    def __init__(
        self,
        client: TelegramClient,
        *,
        redactor: Optional[Redactor] = None,
        min_edit_interval: float = DEFAULT_CARD_MIN_EDIT_INTERVAL,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client = client
        self.redactor = redactor or Redactor()
        self.min_edit_interval = max(0.0, float(min_edit_interval))
        self.time_fn = time_fn
        self._lock = threading.RLock()
        self._cards: Dict[Tuple[str, str], _CardCacheEntry] = {}

    def sanitize(self, text: str) -> str:
        """Redact secrets and bot token from outbound chat text."""
        cleaned = self.redactor.sanitize_text(text or "")
        tok = getattr(self.client, "bot_token", "") or ""
        if tok and tok in cleaned:
            cleaned = cleaned.replace(tok, "[REDACTED_TOKEN]")
        return cleaned[:MAX_MESSAGE_CHARS]

    def render_run_card(
        self,
        run_record: Mapping[str, Any],
        events: Optional[Sequence[Mapping[str, Any]]] = None,
        *,
        interactions: Optional[Mapping[str, Any]] = None,
    ) -> str:
        """Render a concise ASCII-clean Live Status Card from run record and stage events."""
        run_id = str(run_record.get("run_id") or "")
        target = str(run_record.get("target") or run_record.get("slug") or run_id)
        kind = str(run_record.get("kind") or "issue")
        status = str(run_record.get("status") or "queued")
        cur_stage = run_record.get("current_stage")
        overrides = run_record.get("overrides") if isinstance(run_record.get("overrides"), Mapping) else {}
        stages = list(run_record.get("stages") or [])

        lines: List[str] = [
            f"[Along Run] {target} ({kind})",
            f"Run: {run_id} | Status: {status.upper()}",
        ]
        meta_parts: List[str] = []
        if overrides.get("runtime"):
            meta_parts.append(f"runtime={overrides['runtime']}")
        if overrides.get("model"):
            meta_parts.append(f"model={overrides['model']}")
        if overrides.get("effort"):
            meta_parts.append(f"effort={overrides['effort']}")
        if run_record.get("worktree_branch"):
            meta_parts.append(f"branch={run_record['worktree_branch']}")
        if meta_parts:
            lines.append("Config: " + ", ".join(meta_parts))
        if cur_stage:
            lines.append(f"Active Stage: {cur_stage}")

        if stages:
            lines.append("")
            lines.append("Stages:")
            for stg in stages:
                if not isinstance(stg, Mapping):
                    continue
                sid = str(stg.get("id") or "stage")
                st_val = str(stg.get("status") or "pending")
                badge = _STAGE_BADGES.get(st_val, f"[{st_val.upper()}]")
                extras: List[str] = []
                att = stg.get("attempt")
                if isinstance(att, int) and att > 1:
                    extras.append(f"attempt {att}")
                if stg.get("runtime"):
                    rt_info = str(stg["runtime"])
                    if stg.get("model"):
                        rt_info += f"/{stg['model']}"
                    extras.append(rt_info)
                dur = stg.get("duration_ms")
                if isinstance(dur, (int, float)) and dur > 0:
                    extras.append(f"{dur / 1000.0:.1f}s")
                suffix = f" ({', '.join(extras)})" if extras else ""
                lines.append(f"  {badge} {sid}{suffix}")

        esc_history = run_record.get("escalations")
        if isinstance(esc_history, Sequence) and not isinstance(esc_history, (str, bytes)):
            history_lines: List[str] = []
            for item in esc_history:
                if not isinstance(item, Mapping):
                    continue
                op_type = str(item.get("op_type") or item.get("operation") or "operation")
                tool_name = str(item.get("tool_name") or "").strip()
                op_label = f"{op_type} ({tool_name})" if tool_name else op_type
                outcome = str(item.get("outcome") or "").strip().lower()
                by = str(item.get("by") or "operator").strip()
                at_hm = _format_utc_clock(item.get("at") or item.get("timestamp"), with_seconds=False)
                at_part = f" at {at_hm} UTC" if at_hm else ""
                if outcome == "approved":
                    history_lines.append(f"  [OK] {op_label} approved by {by}{at_part}")
                elif outcome == "rejected":
                    history_lines.append(f"  [NO] {op_label} rejected by {by}{at_part}")
                elif outcome == "timeout":
                    history_lines.append(f"  [TIME] {op_label} timed out (denied)")
                elif outcome == "withdrawn":
                    history_lines.append(f"  [--] {op_label} withdrawn")
                elif outcome:
                    history_lines.append(f"  [{outcome.upper()}] {op_label}{at_part}")
            if history_lines:
                lines.append("")
                lines.append("Escalations:")
                lines.extend(history_lines)

        pending_esc = list((interactions or {}).get("escalations") or []) if isinstance(interactions, Mapping) else []
        if pending_esc:
            esc_lines: List[str] = []
            for req in pending_esc:
                if not isinstance(req, Mapping):
                    continue
                op_type = str(req.get("op_type") or "operation")
                detail = str(req.get("redacted_command") or req.get("redacted_detail") or "").strip()[:200]
                exp_hms = _format_utc_clock(req.get("expires_at"), with_seconds=True)
                exp_part = f" (expires {exp_hms} UTC)" if exp_hms else ""
                esc_lines.append(f"  [!] {op_type}: {detail}{exp_part}")
            if esc_lines:
                lines.append("")
                lines.append("Waiting for approval:")
                lines.extend(esc_lines)

        open_questions = list((interactions or {}).get("questions") or []) if isinstance(interactions, Mapping) else []
        if open_questions:
            q_lines: List[str] = []
            for q in open_questions:
                if not isinstance(q, Mapping):
                    continue
                qid = str(q.get("id") or "q-1")
                qtext = str(q.get("question") or "").strip()
                q_lines.append(f"  {qid}: {qtext}")
                opts = q.get("options") if isinstance(q.get("options"), Sequence) and not isinstance(q.get("options"), (str, bytes)) else []
                recommended = str(q.get("recommended") or "").strip()
                for idx, opt in enumerate(opts, start=1):
                    opt_str = str(opt)
                    mark = " *" if recommended and opt_str == recommended else ""
                    q_lines.append(f"    {idx}) {opt_str}{mark}")
            if q_lines:
                lines.append("")
                lines.append("Questions:")
                lines.extend(q_lines)
                lines.append(f"Answer: tap an option or send /answer {run_id} <qid> <text>")

        if events:
            last_ev = events[-1]
            detail = str(last_ev.get("detail") or "").strip()
            if detail and status == "running":
                lines.append("")
                lines.append(f"Latest: {detail}")

        reason = str(run_record.get("reason") or "").strip()
        if reason:
            lines.append("")
            lines.append(f"Note: {reason}")

        if status == "needs-input" and not open_questions:
            lines.append(f"Resume: /resume {run_id}")

        return self.sanitize("\n".join(lines))

    def notify_text(
        self,
        chat_id: Union[int, str],
        text: str,
        *,
        reply_markup: Optional[Mapping[str, Any]] = None,
    ) -> Optional[Union[int, str, bool]]:
        """Send redacted notification text through the Telegram client."""
        safe_text = self.sanitize(text)
        if reply_markup is not None:
            return self.client.send_message(chat_id, safe_text, reply_markup=reply_markup)
        return self.client.send_message(chat_id, safe_text)

    def send_or_update_run_card(
        self,
        run_record: Dict[str, Any],
        events: Optional[Sequence[Mapping[str, Any]]] = None,
        *,
        force: bool = False,
        reply_markup: Optional[Mapping[str, Any]] = None,
        interactions: Optional[Mapping[str, Any]] = None,
    ) -> Optional[int]:
        """Create or update in-place the single Live Status Card for `run_record`."""
        chat_id = run_record.get("chat_id")
        run_id = str(run_record.get("run_id") or "")
        if not chat_id or not run_id:
            return None

        text = self.render_run_card(run_record, events=events, interactions=interactions)
        markup_json = json.dumps(reply_markup, sort_keys=True) if reply_markup is not None else ""
        payload_hash = hashlib.sha256((text + "\n" + markup_json).encode("utf-8")).hexdigest()
        key = (run_id, str(chat_id))
        now = self.time_fn()

        with self._lock:
            entry = self._cards.get(key)
            if entry is None:
                existing_mid = run_record.get("telegram_message_id")
                entry = _CardCacheEntry(
                    message_id=int(existing_mid) if isinstance(existing_mid, int) and not isinstance(existing_mid, bool) else None,
                )
                self._cards[key] = entry

            if payload_hash == entry.last_hash and entry.last_hash != "":
                return entry.message_id

            if not force:
                if now < entry.rate_limited_until:
                    return entry.message_id
                if entry.last_sent_mono > 0 and (now - entry.last_sent_mono) < self.min_edit_interval:
                    return entry.message_id

            # Initial card send (or non-editable mock fallback)
            if entry.message_id is None:
                if entry.non_editable and not force:
                    return None
                try:
                    if reply_markup is not None:
                        res = self.client.send_message(chat_id, text, reply_markup=reply_markup)
                    else:
                        res = self.client.send_message(chat_id, text)
                except (urllib.error.URLError, OSError, ValueError, RuntimeError, TimeoutError):
                    return None
                if isinstance(res, int) and not isinstance(res, bool):
                    entry.message_id = res
                    run_record["telegram_message_id"] = res
                elif res:
                    entry.non_editable = True
                if res:
                    entry.last_hash = payload_hash
                    entry.last_sent_mono = now
                return entry.message_id

            # In-place update via editMessageText
            try:
                ok, _detail = self.client.edit_message_text(
                    chat_id,
                    entry.message_id,
                    text,
                    reply_markup=reply_markup,
                )
                if ok:
                    entry.last_hash = payload_hash
                    entry.last_sent_mono = now
            except TelegramRateLimitError as exc:
                delay = float(exc.retry_after) if exc.retry_after is not None else 5.0
                entry.rate_limited_until = now + max(1.0, delay)
            except (urllib.error.URLError, OSError, ValueError, RuntimeError, TimeoutError):
                return entry.message_id
            return entry.message_id


__all__ = [
    "ALLOWED_UPDATES",
    "API_BASE",
    "CHAT_ENV_VARS",
    "DEFAULT_CARD_MIN_EDIT_INTERVAL",
    "MAX_MESSAGE_CHARS",
    "OperationalChatGateway",
    "TOKEN_ENV_VARS",
    "TelegramAuthError",
    "TelegramChatGateway",
    "TelegramClient",
    "TelegramConflictError",
    "TelegramRateLimitError",
    "TelegramSettings",
    "answer_callback_query",
    "edit_message_text",
    "resolve_settings",
    "send_message",
    "send_message_ex",
    "settings_from_sections",
]
