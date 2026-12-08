#!/usr/bin/env python3
"""alongkit.auth - Pure-stdlib operator session authentication, CSRF, Bot-challenge, and Telegram Login Widget verifier.

Follows ADR-2026-10-29 packaging boundaries: 100% Python stdlib, zero FastAPI/Pydantic imports.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along daemon --help   (or: python scripts/along_exec.py daemon --help)"
    )

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import service_config, textio

SESSION_COOKIE_NAME: str = "along_session"
CSRF_HEADER_NAME: str = "X-CSRF-Token"
DEFAULT_SESSION_TTL_SECONDS: int = 86400 * 7
DEFAULT_CHALLENGE_TTL_SECONDS: int = 300
DEFAULT_WIDGET_MAX_AGE_SECONDS: int = 300

_LOCALHOST_HOSTNAMES: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
_LOCALHOST_ORIGIN_RE = re.compile(
    r"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$",
    re.IGNORECASE,
)


class AuthError(ValueError):
    """Authentication or signature verification failure."""


@dataclass(frozen=True)
class OperatorSession:
    """Verified authenticated operator session extracted from a signed cookie."""

    user_id: str
    name: str
    provider: str
    issued_at: int
    expires_at: int
    csrf_token: str
    jti: str


@dataclass(frozen=True)
class AuthChallenge:
    """Single-use Telegram Bot-challenge login request."""

    challenge_id: str
    nonce: str
    status: str
    created_at: int
    expires_at: int
    bot_deep_link_command: str
    manual_command: str
    telegram_url: Optional[str] = None
    user_id: Optional[str] = None
    operator_name: Optional[str] = None
    approved_at: Optional[int] = None


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - (len(text) % 4)) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def is_https_request(
    scheme: str,
    headers: Mapping[str, str],
    trusted_proxy: bool = False,
) -> bool:
    """Determine whether the incoming request arrived over HTTPS.

    Only honors `X-Forwarded-Proto: https` when `trusted_proxy=True` so spoofed headers
    on direct connections cannot break cookie handling or bind safety.
    """
    if (scheme or "").strip().lower() == "https":
        return True
    if trusted_proxy:
        lower_headers = {str(k).lower(): str(v) for k, v in headers.items()}
        proto_header = lower_headers.get("x-forwarded-proto", "")
        first_proto = proto_header.split(",")[0].strip().lower()
        if first_proto == "https":
            return True
    return False


def is_localhost_bind_host(host: Optional[str]) -> bool:
    """Return True if bind host is loopback-only (`127.0.0.1`, `localhost`, `::1`)."""
    cleaned = (host or "").strip().lower()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    return cleaned in ("127.0.0.1", "localhost", "::1")


def normalize_origin(url_or_origin: Optional[str]) -> Optional[str]:
    """Normalize URL/Origin string to `scheme://netloc` (lowercase host + port)."""
    raw = (url_or_origin or "").strip()
    if not raw or raw.lower() == "null":
        return None
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def is_allowed_origin(
    origin: Optional[str],
    public_url: Optional[str] = None,
) -> bool:
    """Return True only for loopback origins or exact configured `public_url` origin."""
    norm = normalize_origin(origin)
    if not norm:
        return False
    if _LOCALHOST_ORIGIN_RE.match(norm):
        return True
    if public_url:
        pub_norm = normalize_origin(public_url)
        if pub_norm and norm == pub_norm:
            return True
    return False


def parse_login_nonce_command(command: Optional[str], arg: Optional[str]) -> Optional[str]:
    """Extract Bot-challenge nonce from `/start login_<nonce>` or `/login <nonce>`."""
    cmd = (command or "").strip().lower()
    cleaned_arg = (arg or "").strip()
    if cmd == "start" and cleaned_arg.startswith("login_"):
        nonce = cleaned_arg[len("login_"):].strip()
        return nonce or None
    if cmd == "login" and cleaned_arg:
        return cleaned_arg.split()[0].strip() or None
    return None


class OperatorAuthProvider:
    """Manages fail-closed operator sessions, CSRF tokens, Bot-challenges, and Login Widget."""

    def __init__(
        self,
        operators: Sequence[service_config.OperatorEntry] = (),
        *,
        cookie_secret: str = "",
        bot_token: str = "",
        bot_username: Optional[str] = None,
        public_url: Optional[str] = None,
        trusted_proxy: bool = False,
        challenges_path: Optional[str] = None,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        challenge_ttl_seconds: int = DEFAULT_CHALLENGE_TTL_SECONDS,
        widget_max_age_seconds: int = DEFAULT_WIDGET_MAX_AGE_SECONDS,
    ) -> None:
        self._operators: List[service_config.OperatorEntry] = list(operators)
        secret_text = (cookie_secret or "").strip()
        if secret_text:
            self._secret_bytes = secret_text.encode("utf-8")
            self._ephemeral_secret = False
        else:
            self._secret_bytes = secrets.token_bytes(32)
            self._ephemeral_secret = True

        self.bot_token = (bot_token or "").strip()
        self.bot_username = (bot_username or "").strip().lstrip("@") or None
        self.public_url = (public_url or "").strip() or None
        self.trusted_proxy = bool(trusted_proxy)
        self.challenges_path = os.path.abspath(challenges_path) if challenges_path else None
        self.session_ttl_seconds = max(60, int(session_ttl_seconds))
        self.challenge_ttl_seconds = max(30, int(challenge_ttl_seconds))
        self.widget_max_age_seconds = max(30, int(widget_max_age_seconds))

        self._lock = threading.RLock()
        self._challenges: Dict[str, Dict[str, Any]] = {}

    @property
    def operators(self) -> List[service_config.OperatorEntry]:
        return list(self._operators)

    @property
    def has_operators(self) -> bool:
        return len(self._operators) > 0

    def is_login_widget_enabled(self) -> bool:
        """True only when HTTPS `public_url` and `bot_token` are configured."""
        if not self.bot_token or not self.public_url:
            return False
        parsed = urllib.parse.urlsplit(self.public_url)
        return parsed.scheme.lower() == "https" and bool(parsed.netloc)

    def find_operator(self, user_id: Union[int, str, None]) -> Optional[service_config.OperatorEntry]:
        """Strictly match immutable numeric Telegram user_id against configured operators."""
        norm = service_config.normalize_numeric_id(user_id, allow_negative=False)
        if not norm:
            return None
        for op in self._operators:
            if op.telegram_id == norm:
                return op
        return None

    # -----------------------------------------------------------------------
    # Signed Cookie Sessions & CSRF
    # -----------------------------------------------------------------------

    def issue_session(
        self,
        operator: service_config.OperatorEntry,
        *,
        provider: str = "telegram",
        now: Optional[float] = None,
    ) -> Tuple[str, OperatorSession]:
        """Issue an HMAC-SHA256 signed session cookie token and associated OperatorSession."""
        if not operator.telegram_id:
            raise AuthError("Operator lacks immutable numeric telegram_id")
        now_int = int(time.time() if now is None else now)
        exp_int = now_int + self.session_ttl_seconds
        jti = secrets.token_hex(12)
        csrf_token = secrets.token_urlsafe(24)

        payload_dict = {
            "sub": operator.telegram_id,
            "name": operator.name,
            "provider": provider,
            "iat": now_int,
            "exp": exp_int,
            "jti": jti,
            "csrf": csrf_token,
        }
        payload_b64 = _b64u_encode(json.dumps(payload_dict, separators=(",", ":"), sort_keys=True).encode("utf-8"))
        sig_hex = hmac.new(self._secret_bytes, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        token = f"{payload_b64}.{sig_hex}"
        sess = OperatorSession(
            user_id=operator.telegram_id,
            name=operator.name,
            provider=provider,
            issued_at=now_int,
            expires_at=exp_int,
            csrf_token=csrf_token,
            jti=jti,
        )
        return token, sess

    def verify_session_token(
        self,
        token: Optional[str],
        *,
        now: Optional[float] = None,
    ) -> Optional[OperatorSession]:
        """Verify HMAC signature, expiry, and live operator allowlist membership (fail-closed)."""
        if not token or not isinstance(token, str) or "." not in token:
            return None
        payload_b64, provided_sig = token.split(".", 1)
        if not payload_b64 or not provided_sig:
            return None
        expected_sig = hmac.new(self._secret_bytes, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, provided_sig.strip().lower()):
            return None

        try:
            raw_json = _b64u_decode(payload_b64).decode("utf-8")
            payload = json.loads(raw_json)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None

        now_int = int(time.time() if now is None else now)
        try:
            exp_int = int(payload.get("exp") or 0)
            iat_int = int(payload.get("iat") or 0)
        except (ValueError, TypeError):
            return None
        if exp_int <= now_int:
            return None

        sub = str(payload.get("sub") or "").strip()
        op = self.find_operator(sub)
        if op is None:
            return None

        csrf_token = str(payload.get("csrf") or "")
        jti = str(payload.get("jti") or "")
        if not csrf_token or not jti:
            return None

        return OperatorSession(
            user_id=op.telegram_id or sub,
            name=op.name,
            provider=str(payload.get("provider") or "telegram"),
            issued_at=iat_int,
            expires_at=exp_int,
            csrf_token=csrf_token,
            jti=jti,
        )

    @staticmethod
    def verify_csrf(session_obj: Optional[OperatorSession], header_token: Optional[str]) -> bool:
        """Constant-time validation of `X-CSRF-Token` against the active session's bound CSRF token."""
        if session_obj is None or not header_token:
            return False
        return hmac.compare_digest(session_obj.csrf_token, str(header_token).strip())

    # -----------------------------------------------------------------------
    # Single-Use Bot-Challenge Store
    # -----------------------------------------------------------------------

    def _load_challenges_unlocked(self, now_int: int) -> Dict[str, Dict[str, Any]]:
        data: Dict[str, Dict[str, Any]] = {}
        if self.challenges_path and os.path.isfile(self.challenges_path):
            try:
                raw = textio.read_text(self.challenges_path, strict=False)
                parsed = json.loads(raw) if raw.strip() else {}
                if isinstance(parsed, dict):
                    items = parsed.get("challenges", parsed)
                    if isinstance(items, dict):
                        for k, v in items.items():
                            if isinstance(v, dict):
                                data[str(k)] = dict(v)
            except (OSError, json.JSONDecodeError, ValueError):
                data = {}
        else:
            data = dict(self._challenges)

        # Prune expired challenges
        cleaned: Dict[str, Dict[str, Any]] = {}
        for cid, rec in data.items():
            try:
                exp = int(rec.get("expires_at") or 0)
            except (ValueError, TypeError):
                continue
            if exp > now_int:
                cleaned[cid] = rec
        return cleaned

    def _save_challenges_unlocked(self, challenges: Dict[str, Dict[str, Any]]) -> None:
        self._challenges = dict(challenges)
        if self.challenges_path:
            parent = os.path.dirname(self.challenges_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            payload = {"schema": 1, "challenges": challenges}
            textio.write_text(self.challenges_path, json.dumps(payload, indent=2) + "\n", newline="\n")

    def _record_to_challenge(self, rec: Mapping[str, Any]) -> AuthChallenge:
        nonce = str(rec["nonce"])
        deep_cmd = f"/start login_{nonce}"
        manual_cmd = f"/login {nonce}"
        tg_url = f"https://t.me/{self.bot_username}?start=login_{nonce}" if self.bot_username else None
        return AuthChallenge(
            challenge_id=str(rec["challenge_id"]),
            nonce=nonce,
            status=str(rec.get("status") or "pending"),
            created_at=int(rec.get("created_at") or 0),
            expires_at=int(rec.get("expires_at") or 0),
            bot_deep_link_command=deep_cmd,
            manual_command=manual_cmd,
            telegram_url=tg_url,
            user_id=str(rec["user_id"]) if rec.get("user_id") else None,
            operator_name=str(rec["operator_name"]) if rec.get("operator_name") else None,
            approved_at=int(rec["approved_at"]) if rec.get("approved_at") is not None else None,
        )

    def create_challenge(
        self,
        *,
        ttl_seconds: Optional[int] = None,
        now: Optional[float] = None,
    ) -> AuthChallenge:
        """Create a new short-lived single-use Bot-challenge (default 300s TTL)."""
        now_int = int(time.time() if now is None else now)
        ttl = max(30, int(ttl_seconds if ttl_seconds is not None else self.challenge_ttl_seconds))
        challenge_id = secrets.token_urlsafe(16)
        nonce = secrets.token_hex(12)
        rec: Dict[str, Any] = {
            "challenge_id": challenge_id,
            "nonce": nonce,
            "status": "pending",
            "created_at": now_int,
            "expires_at": now_int + ttl,
            "user_id": None,
            "operator_name": None,
            "approved_at": None,
        }
        with self._lock:
            store = self._load_challenges_unlocked(now_int)
            store[challenge_id] = rec
            self._save_challenges_unlocked(store)
        return self._record_to_challenge(rec)

    def approve_challenge_by_nonce(
        self,
        nonce: str,
        user_id: Union[int, str, None],
        *,
        now: Optional[float] = None,
    ) -> Tuple[bool, str, Optional[AuthChallenge]]:
        """Approve a pending Bot-challenge from an authorized operator's Telegram user_id."""
        op = self.find_operator(user_id)
        if op is None:
            return False, "Access denied: unauthorized operator ID.", None

        cleaned_nonce = (nonce or "").strip()
        if not cleaned_nonce:
            return False, "Invalid or empty login challenge code.", None

        now_int = int(time.time() if now is None else now)
        with self._lock:
            store = self._load_challenges_unlocked(now_int)
            matched_cid: Optional[str] = None
            for cid, rec in store.items():
                rec_nonce = str(rec.get("nonce") or "")
                if rec.get("status") == "pending" and rec_nonce and hmac.compare_digest(rec_nonce, cleaned_nonce):
                    matched_cid = cid
                    break

            if matched_cid is None:
                self._save_challenges_unlocked(store)
                return False, "Login challenge not found, expired, or already used.", None

            rec = dict(store[matched_cid])
            rec["status"] = "approved"
            rec["user_id"] = op.telegram_id
            rec["operator_name"] = op.name
            rec["approved_at"] = now_int
            store[matched_cid] = rec
            self._save_challenges_unlocked(store)
            return True, f"Dashboard login approved for {op.name}.", self._record_to_challenge(rec)

    def consume_challenge(
        self,
        challenge_id: str,
        *,
        now: Optional[float] = None,
    ) -> Tuple[str, Optional[OperatorSession], Optional[str]]:
        """Poll or consume a Bot-challenge once approved.

        Returns `(status, session, token)`:
        - `("not_found", None, None)` when unknown or expired
        - `("pending", None, None)` when waiting for Telegram approval
        - `("denied", None, None)` if operator is no longer allowlisted
        - `("approved", OperatorSession, signed_token)` on single-use consumption
        """
        cleaned_id = (challenge_id or "").strip()
        if not cleaned_id:
            return "not_found", None, None

        now_int = int(time.time() if now is None else now)
        with self._lock:
            store = self._load_challenges_unlocked(now_int)
            rec = store.get(cleaned_id)
            if rec is None:
                self._save_challenges_unlocked(store)
                return "not_found", None, None

            status = str(rec.get("status") or "pending")
            if status == "pending":
                return "pending", None, None

            # Single-use: consume immediately whether approved or revoked
            store.pop(cleaned_id, None)
            self._save_challenges_unlocked(store)

            if status != "approved":
                return "not_found", None, None

            op = self.find_operator(rec.get("user_id"))
            if op is None:
                return "denied", None, None

            token, sess = self.issue_session(op, provider="telegram-bot-challenge", now=now_int)
            return "approved", sess, token

    # -----------------------------------------------------------------------
    # Telegram Login Widget Verification (Optional HTTPS Mode)
    # -----------------------------------------------------------------------

    def verify_telegram_widget(
        self,
        payload: Mapping[str, Any],
        *,
        now: Optional[float] = None,
    ) -> Tuple[str, OperatorSession]:
        """Verify Telegram Login Widget HMAC-SHA256 payload and return `(token, OperatorSession)`."""
        if not self.bot_token:
            raise AuthError("Telegram bot token is not configured for Login Widget verification")

        provided_hash = str(payload.get("hash") or "").strip().lower()
        if not provided_hash:
            raise AuthError("Missing Telegram Login Widget hash")

        raw_auth_date = payload.get("auth_date")
        try:
            auth_date = int(raw_auth_date)  # type: ignore[arg-type]
        except (ValueError, TypeError) as exc:
            raise AuthError("Invalid Telegram Login Widget auth_date") from exc

        now_int = int(time.time() if now is None else now)
        if now_int - auth_date > self.widget_max_age_seconds:
            raise AuthError("Telegram Login Widget payload expired (auth_date too old)")
        if auth_date - now_int > 60:
            raise AuthError("Telegram Login Widget auth_date is too far in the future")

        check_pairs: List[str] = []
        for k in sorted(payload.keys()):
            if k == "hash":
                continue
            val = payload[k]
            if val is None or val == "":
                continue
            check_pairs.append(f"{k}={val}")
        data_check_string = "\n".join(check_pairs)

        secret_key = hashlib.sha256(self.bot_token.encode("utf-8")).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest().lower()
        if not hmac.compare_digest(expected_hash, provided_hash):
            raise AuthError("Invalid Telegram Login Widget signature")

        op = self.find_operator(payload.get("id"))
        if op is None:
            raise AuthError("Access denied: Telegram user is not in configured operators allowlist")

        return self.issue_session(op, provider="telegram-widget", now=now_int)


__all__ = [
    "AuthChallenge",
    "AuthError",
    "CSRF_HEADER_NAME",
    "DEFAULT_CHALLENGE_TTL_SECONDS",
    "DEFAULT_SESSION_TTL_SECONDS",
    "DEFAULT_WIDGET_MAX_AGE_SECONDS",
    "OperatorAuthProvider",
    "OperatorSession",
    "SESSION_COOKIE_NAME",
    "is_allowed_origin",
    "is_https_request",
    "is_localhost_bind_host",
    "normalize_origin",
    "parse_login_nonce_command",
]
