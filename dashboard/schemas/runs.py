"""Pydantic v2 schemas for unified service authentication and run supervision."""

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class AuthStatusResponse(BaseModel):
    """Current operator authentication and service-mode status."""

    model_config = ConfigDict(extra="ignore")

    service_mode: bool = Field(..., description="True when running under along serve / along daemon --web")
    authenticated: bool = Field(default=False, description="True if caller holds a valid signed operator session")
    user_id: Optional[str] = Field(None, description="Authenticated operator numeric user ID")
    operator_name: Optional[str] = Field(None, description="Authenticated operator display name")
    provider: Optional[str] = Field(None, description="Authentication provider used")
    csrf_token: Optional[str] = Field(None, description="Session-bound X-CSRF-Token value")
    login_widget_enabled: bool = Field(default=False, description="True when HTTPS public_url + bot_token allow Telegram Login Widget")
    bot_username: Optional[str] = Field(None, description="Configured Telegram bot username (without @)")
    public_url: Optional[str] = Field(None, description="Configured public HTTPS base URL if any")
    operators_configured: bool = Field(default=False, description="True if at least one operator allowlist entry is configured")
    default_runtime: Optional[str] = Field(default=None, description="Resolved default LLM execution runtime if configured")


class AuthChallengeCreateResponse(BaseModel):
    """Newly created single-use Telegram Bot-challenge login prompt."""

    model_config = ConfigDict(extra="ignore")

    challenge_id: str = Field(..., description="Challenge polling identifier")
    expires_at: int = Field(..., description="Unix epoch expiration timestamp")
    bot_deep_link_command: str = Field(..., description="Command sent to Telegram bot, e.g. /start login_<nonce>")
    manual_command: str = Field(..., description="Manual fallback command, e.g. /login <nonce>")
    telegram_url: Optional[str] = Field(None, description="Direct https://t.me/<bot>?start=login_<nonce> URL if bot_username is configured")


class AuthChallengeStatusResponse(BaseModel):
    """Polling result for an active Telegram Bot-challenge."""

    model_config = ConfigDict(extra="ignore")

    status: Literal["pending", "approved", "not_found", "denied"] = Field(..., description="Current challenge state")
    authenticated: bool = Field(default=False, description="True once approved and session cookie issued")
    user_id: Optional[str] = Field(None, description="Operator numeric user ID if approved")
    operator_name: Optional[str] = Field(None, description="Operator display name if approved")
    csrf_token: Optional[str] = Field(None, description="Session-bound X-CSRF-Token if approved")


class TelegramWidgetAuthRequest(BaseModel):
    """Telegram Login Widget HMAC verification payload."""

    model_config = ConfigDict(extra="ignore")

    id: int = Field(..., description="Immutable numeric Telegram user ID")
    auth_date: int = Field(..., description="Unix timestamp from Telegram Login Widget")
    hash: str = Field(..., description="Telegram HMAC-SHA256 verification hash")
    first_name: Optional[str] = Field(None, description="Telegram user first name")
    last_name: Optional[str] = Field(None, description="Telegram user last name")
    username: Optional[str] = Field(None, description="Telegram username")
    photo_url: Optional[str] = Field(None, description="Telegram avatar URL")


class AuthLogoutResponse(BaseModel):
    """Logout confirmation payload."""

    model_config = ConfigDict(extra="ignore")

    ok: bool = Field(default=True, description="True when session cookie was cleared")


class RunStageSchema(BaseModel):
    """Execution summary for one stage or step of a run."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., description="Stage or step identifier")
    status: str = Field(..., description="Stage status (pending, running, retry, passed, skipped, needs-input, failed)")
    attempt: Optional[int] = Field(1, description="Execution attempt counter")
    runtime: Optional[str] = Field(None, description="Runtime adapter used for stage")
    model: Optional[str] = Field(None, description="Model identifier")
    effort: Optional[str] = Field(None, description="Reasoning effort level")
    duration_ms: float = Field(default=0.0, description="Stage duration in milliseconds")
    detail: str = Field(default="", description="Latest stage status detail")


class RunSummarySchema(BaseModel):
    """Disk-backed run supervision record."""

    model_config = ConfigDict(extra="ignore")

    run_id: str = Field(..., description="Unique run identifier")
    kind: Literal["issue", "pipeline"] = Field(..., description="Run dispatch kind")
    target: str = Field(..., description="Target issue slug or pipeline name/path")
    slug: Optional[str] = Field(None, description="Bound issue slug if any")
    pipeline: Optional[str] = Field(None, description="Pipeline template or path if kind=pipeline")
    status: str = Field(..., description="Run status (queued, running, needs-input, completed, failed, cancelled, interrupted, timeout, blocked, dry-run)")
    dry_run: bool = Field(default=False, description="True for dry-run preview")
    worktree: bool = Field(default=False, description="True if isolated git worktree was used")
    worktree_slug: Optional[str] = Field(None, description="Isolated worktree slug")
    worktree_branch: Optional[str] = Field(None, description="Isolated git branch name")
    pid: Optional[int] = Field(None, description="Active child subprocess PID if running")
    chat_id: Optional[str] = Field(None, description="Bound Telegram chat ID for Live Status Card updates")
    requested_by: Optional[str] = Field(None, description="Operator ID that dispatched the run")
    telegram_message_id: Optional[int] = Field(None, description="Telegram Live Status Card message_id")
    created_at: Optional[str] = Field(None, description="ISO 8601 creation timestamp")
    started_at: Optional[str] = Field(None, description="ISO 8601 start timestamp")
    finished_at: Optional[str] = Field(None, description="ISO 8601 completion timestamp")
    exit_code: Optional[int] = Field(None, description="Worker subprocess exit code")
    current_stage: Optional[str] = Field(None, description="Currently active or last stage ID")
    from_stage: Optional[str] = Field(None, description="Requested starting or resumed stage ID")
    resume: bool = Field(default=False, description="True if resuming from checkpoint")
    stages: List[RunStageSchema] = Field(default_factory=list, description="Ordered stage progress list")
    reason: Optional[str] = Field(None, description="Pause, failure, or cancellation note")


class CreateRunRequest(BaseModel):
    """Request body to enqueue an issue or declarative stages pipeline run."""

    model_config = ConfigDict(extra="ignore")

    kind: Literal["issue", "pipeline"] = Field(default="issue", description="Execution kind")
    slug: Optional[str] = Field(None, description="Issue slug (required when kind=issue; optional issue binding for pipeline)")
    pipeline: Optional[str] = Field(None, description="Pipeline template name or path (required when kind=pipeline)")
    runtime: Optional[str] = Field(None, description="Optional runtime override")
    model: Optional[str] = Field(None, description="Optional model override")
    effort: Optional[str] = Field(None, description="Optional reasoning effort override")
    timeout: Optional[int] = Field(None, ge=1, description="Optional timeout override in seconds")
    worktree: Optional[bool] = Field(None, description="Optional isolated worktree override")
    dry_run: Optional[bool] = Field(None, description="Dry-run preview mode")
    from_stage: Optional[str] = Field(None, description="Optional starting stage ID for pipelines")
    set_vars: Dict[str, str] = Field(default_factory=dict, description="Pipeline template variable overrides")
    chat_id: Optional[str] = Field(None, description="Optional explicit Telegram chat_id for Live Status Card")


class ResumeRunRequest(BaseModel):
    """Request body to resume a paused needs-input run."""

    model_config = ConfigDict(extra="ignore")

    from_stage: Optional[str] = Field(None, description="Optional stage ID override when resuming pipeline")
    answer: Optional[str] = Field(None, description="Optional operator answer recorded to open questions")
    set_vars: Dict[str, str] = Field(default_factory=dict, description="Updated pipeline variable overrides")


class PipelinesListResponse(BaseModel):
    """Available built-in and repository pipeline template names."""

    model_config = ConfigDict(extra="ignore")

    pipelines: List[str] = Field(default_factory=list, description="Available pipeline template names")
