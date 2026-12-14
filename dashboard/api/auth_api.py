"""Authentication, session cookie, CSRF, and Bot-challenge API routes."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from alongkit import auth, service_config
from ..schemas.runs import (
    AuthChallengeCreateResponse,
    AuthChallengeStatusResponse,
    AuthLogoutResponse,
    AuthStatusResponse,
    TelegramWidgetAuthRequest,
)

router = APIRouter(prefix="/auth", tags=["Auth"])


def _app_auth_provider(request: Request) -> Optional[auth.OperatorAuthProvider]:
    return getattr(request.app.state, "auth_provider", None)


def _check_origin_header(request: Request, provider: Optional[auth.OperatorAuthProvider]) -> None:
    """Reject cross-origin mutating requests when Origin/Referer is present and disallowed."""
    public_url = provider.public_url if provider is not None else None
    origin = request.headers.get("origin")
    if origin is not None:
        if not auth.is_allowed_origin(origin, public_url=public_url):
            raise HTTPException(status_code=403, detail="Origin not allowed")
        return
    referer = request.headers.get("referer")
    if referer is not None and not auth.is_allowed_origin(referer, public_url=public_url):
        raise HTTPException(status_code=403, detail="Referer origin not allowed")


def _set_session_cookie(
    response: Response,
    request: Request,
    provider: auth.OperatorAuthProvider,
    token: str,
) -> None:
    is_https = auth.is_https_request(
        request.url.scheme,
        request.headers,
        trusted_proxy=provider.trusted_proxy,
    )
    response.set_cookie(
        key=auth.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=provider.session_ttl_seconds,
        path="/",
    )


def get_optional_operator_session(request: Request) -> Optional[auth.OperatorSession]:
    """Return verified OperatorSession from cookie if present and valid, else None."""
    provider = _app_auth_provider(request)
    if provider is None:
        return None
    token = request.cookies.get(auth.SESSION_COOKIE_NAME)
    return provider.verify_session_token(token)


def require_authenticated_operator(request: Request) -> Optional[auth.OperatorSession]:
    """Fail-closed auth dependency when `service_mode=True`; no-op in standalone `along dash --web`."""
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    if not service_mode:
        return None

    provider = _app_auth_provider(request)
    if provider is None or not provider.has_operators:
        raise HTTPException(
            status_code=401,
            detail="Authentication required; configure operators in host service config.",
        )

    sess = get_optional_operator_session(request)
    if sess is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return sess


def require_csrf_and_origin(
    request: Request,
    sess: Optional[auth.OperatorSession] = Depends(require_authenticated_operator),
) -> auth.OperatorSession:
    """Enforce session auth, Origin/Referer check, and `X-CSRF-Token` on mutating endpoints."""
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    if not service_mode:
        raise HTTPException(
            status_code=503,
            detail="Run supervisor is only active under 'along serve' / 'along daemon --web'",
        )

    provider = _app_auth_provider(request)
    _check_origin_header(request, provider)

    if sess is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    csrf_header = request.headers.get(auth.CSRF_HEADER_NAME)
    if not auth.OperatorAuthProvider.verify_csrf(sess, csrf_header):
        raise HTTPException(status_code=403, detail="Invalid or missing X-CSRF-Token")
    return sess


@router.get("/status", response_model=AuthStatusResponse, summary="Get authentication and service-mode status")
def get_auth_status(request: Request) -> AuthStatusResponse:
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    provider = _app_auth_provider(request)
    sess = get_optional_operator_session(request) if service_mode else None
    supervisor = getattr(request.app.state, "supervisor", None)
    collector = getattr(request.app.state, "collector", None)
    default_runtime: Optional[str] = None
    if supervisor is not None:
        default_runtime = service_config.resolve_operational_defaults(
            getattr(supervisor, "repo_root", None),
            service_config_path=getattr(supervisor, "service_config_path", None),
            global_dir=getattr(supervisor, "global_dir", None),
        ).runtime
    elif collector is not None:
        default_runtime = service_config.resolve_operational_defaults(str(collector.repo_root)).runtime
    return AuthStatusResponse(
        service_mode=service_mode,
        authenticated=sess is not None,
        user_id=sess.user_id if sess else None,
        operator_name=sess.name if sess else None,
        provider=sess.provider if sess else None,
        csrf_token=sess.csrf_token if sess else None,
        login_widget_enabled=provider.is_login_widget_enabled() if provider else False,
        bot_username=provider.bot_username if provider else None,
        public_url=provider.public_url if provider else None,
        operators_configured=provider.has_operators if provider else False,
        default_runtime=default_runtime,
    )


@router.post("/challenge", response_model=AuthChallengeCreateResponse, summary="Create a Telegram Bot-challenge login nonce")
def create_auth_challenge(request: Request) -> AuthChallengeCreateResponse:
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    provider = _app_auth_provider(request)
    if not service_mode or provider is None:
        raise HTTPException(
            status_code=503,
            detail="Run supervisor is only active under 'along serve' / 'along daemon --web'",
        )
    if not provider.has_operators:
        raise HTTPException(
            status_code=403,
            detail="No operators configured in host service configuration.",
        )
    _check_origin_header(request, provider)
    challenge = provider.create_challenge()
    return AuthChallengeCreateResponse(
        challenge_id=challenge.challenge_id,
        expires_at=challenge.expires_at,
        bot_deep_link_command=challenge.bot_deep_link_command,
        manual_command=challenge.manual_command,
        telegram_url=challenge.telegram_url,
    )


@router.get("/challenge/{challenge_id}", response_model=AuthChallengeStatusResponse, summary="Poll or consume a Telegram Bot-challenge")
def poll_auth_challenge(
    challenge_id: str,
    request: Request,
    response: Response,
) -> AuthChallengeStatusResponse:
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    provider = _app_auth_provider(request)
    if not service_mode or provider is None:
        raise HTTPException(
            status_code=503,
            detail="Run supervisor is only active under 'along serve' / 'along daemon --web'",
        )

    state, sess, token = provider.consume_challenge(challenge_id)
    if state == "approved" and sess is not None and token is not None:
        _set_session_cookie(response, request, provider, token)
        return AuthChallengeStatusResponse(
            status="approved",
            authenticated=True,
            user_id=sess.user_id,
            operator_name=sess.name,
            csrf_token=sess.csrf_token,
        )
    return AuthChallengeStatusResponse(
        status=state if state in ("pending", "approved", "not_found", "denied") else "not_found",
        authenticated=False,
    )


@router.post("/telegram-widget", response_model=AuthStatusResponse, summary="Authenticate using HTTPS Telegram Login Widget HMAC")
def login_telegram_widget(
    payload: TelegramWidgetAuthRequest,
    request: Request,
    response: Response,
) -> AuthStatusResponse:
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    provider = _app_auth_provider(request)
    if not service_mode or provider is None:
        raise HTTPException(
            status_code=503,
            detail="Run supervisor is only active under 'along serve' / 'along daemon --web'",
        )
    _check_origin_header(request, provider)
    if not provider.is_login_widget_enabled():
        raise HTTPException(
            status_code=400,
            detail="Telegram Login Widget requires HTTPS public_url and bot_token.",
        )

    try:
        token, sess = provider.verify_telegram_widget(payload.model_dump(exclude_none=True))
    except auth.AuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    _set_session_cookie(response, request, provider, token)
    return AuthStatusResponse(
        service_mode=True,
        authenticated=True,
        user_id=sess.user_id,
        operator_name=sess.name,
        provider=sess.provider,
        csrf_token=sess.csrf_token,
        login_widget_enabled=provider.is_login_widget_enabled(),
        bot_username=provider.bot_username,
        public_url=provider.public_url,
        operators_configured=provider.has_operators,
    )


@router.post("/logout", response_model=AuthLogoutResponse, summary="Clear operator session cookie")
def logout_auth(request: Request, response: Response) -> AuthLogoutResponse:
    provider = _app_auth_provider(request)
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    if service_mode and provider is not None:
        _check_origin_header(request, provider)
        sess = get_optional_operator_session(request)
        if sess is not None:
            csrf_header = request.headers.get(auth.CSRF_HEADER_NAME)
            if not auth.OperatorAuthProvider.verify_csrf(sess, csrf_header):
                raise HTTPException(status_code=403, detail="Invalid or missing X-CSRF-Token")
    response.delete_cookie(key=auth.SESSION_COOKIE_NAME, path="/")
    return AuthLogoutResponse(ok=True)
