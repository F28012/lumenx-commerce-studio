"""App access & account-login boundary for remote LumenX deployments.

The default local mode is intentionally disabled. Remote mode supports:
- Multi-user username/password account login backed by ``UserAccountStore``
  (scrypt password hashes, admin-managed accounts, session revocation).
- Optional single-token access (``LUMENX_ACCESS_TOKEN`` >= 32 bytes) for CLI
  Bearer auth or legacy desktop/remote bridge compatibility.
"""

from __future__ import annotations

from collections import deque
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Iterable
from urllib.parse import urlsplit, urlunsplit
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .user_accounts import UserAccountError, UserAccountStore


SESSION_COOKIE_NAME = "__Host-lumenx_session"
INSECURE_SESSION_COOKIE_NAME = "lumenx_session"
DEFAULT_SESSION_TTL_SECONDS = 12 * 60 * 60
DEFAULT_MAX_SESSIONS = 128
_MIN_TOKEN_BYTES = 32
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_SAFE_PUBLIC_METHODS = {"GET", "HEAD"}
_CORS_METHODS = "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS"
_CORS_HEADERS = "Authorization, Content-Type, Range, X-LumenX-Environment"
_EXPOSE_HEADERS = "Content-Disposition, Content-Range, Accept-Ranges"
_MAX_LOGIN_BODY_BYTES = 4096
_RATE_LIMIT_WINDOW_SECONDS = 300
_RATE_LIMIT_MAX_FAILURES = 10


class _BodyTooLarge(Exception):
    pass


@dataclass
class SessionEntry:
    expires_at: float
    username: str | None = None
    role: str = "admin"
    auth_mode: str = "token"


@dataclass
class AppAccessConfig:
    mode: str = "local"
    token: str | None = field(default=None, repr=False)
    allowed_origins: tuple[str, ...] = ()
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS
    max_sessions: int = DEFAULT_MAX_SESSIONS
    cookie_secure: bool = True

    @property
    def auth_required(self) -> bool:
        return self.mode == "remote"

    @property
    def cookie_name(self) -> str:
        return SESSION_COOKIE_NAME if self.cookie_secure else INSECURE_SESSION_COOKIE_NAME


@dataclass
class AppAccessState:
    config: AppAccessConfig = field(default_factory=AppAccessConfig)
    sessions: dict[str, SessionEntry] = field(default_factory=dict)
    user_store: UserAccountStore | None = None
    _failed_logins: dict[str, deque[float]] = field(default_factory=dict)

    def configure(self, config: AppAccessConfig, *, user_store: UserAccountStore | None = None) -> None:
        self.config = config
        if user_store is not None:
            self.user_store = user_store
        self.sessions.clear()
        self._failed_logins.clear()

    def auth_modes(self) -> list[str]:
        modes: list[str] = []
        if self.user_store is not None and self.user_store.has_enabled_users():
            modes.append("account")
        if self.config.token:
            modes.append("token")
        return modes

    def cleanup(self, *, now: float | None = None) -> None:
        current = time.time() if now is None else now
        expired = [sid for sid, entry in self.sessions.items() if entry.expires_at <= current]
        for sid in expired:
            self.sessions.pop(sid, None)
        while len(self.sessions) > self.config.max_sessions:
            oldest = min(self.sessions, key=lambda key: self.sessions[key].expires_at)
            self.sessions.pop(oldest, None)

    def create_session(
        self,
        *,
        username: str | None = None,
        role: str = "admin",
        auth_mode: str = "token",
    ) -> str:
        self.cleanup()
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = SessionEntry(
            expires_at=time.time() + self.config.session_ttl_seconds,
            username=username,
            role=role,
            auth_mode=auth_mode,
        )
        self.cleanup()
        return sid

    def get_session(self, sid: str | None) -> SessionEntry | None:
        if not sid:
            return None
        self.cleanup()
        entry = self.sessions.get(sid)
        if entry is None or entry.expires_at <= time.time():
            self.sessions.pop(sid, None)
            return None
        return entry

    def validate_session(self, sid: str | None) -> bool:
        return self.get_session(sid) is not None

    def revoke_session(self, sid: str | None) -> None:
        if sid:
            self.sessions.pop(sid, None)

    def revoke_user_sessions(self, username: str, *, except_sid: str | None = None) -> None:
        target = username.strip().lower()
        to_remove = [
            sid for sid, entry in self.sessions.items()
            if entry.username == target and sid != except_sid
        ]
        for sid in to_remove:
            self.sessions.pop(sid, None)

    def is_rate_limited(self, key: str) -> bool:
        now = time.time()
        bucket = self._failed_logins.get(key)
        if not bucket:
            return False
        cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if not bucket:
            self._failed_logins.pop(key, None)
            return False
        return len(bucket) >= _RATE_LIMIT_MAX_FAILURES

    def record_login_failure(self, key: str) -> None:
        now = time.time()
        bucket = self._failed_logins.setdefault(key, deque())
        cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        bucket.append(now)

    def clear_login_failures(self, key: str) -> None:
        self._failed_logins.pop(key, None)


def _constant_time_equal(left: str, right: str) -> bool:
    try:
        return secrets.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
    except UnicodeError:
        return False


def _normalize_mode(value: str | None) -> str:
    mode = (value or "local").strip().lower()
    if mode not in {"local", "remote"}:
        raise ValueError("LUMENX_ACCESS_MODE must be 'local' or 'remote'")
    return mode


def _normalize_origin(value: str) -> str:
    origin = value.strip().rstrip("/")
    if origin in {"", "*", "null"}:
        raise ValueError("LUMENX_ACCESS_ALLOWED_ORIGINS must contain explicit http(s) origins")
    parsed = urlsplit(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("LUMENX_ACCESS_ALLOWED_ORIGINS must contain explicit http(s) origins")
    if parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("LUMENX_ACCESS_ALLOWED_ORIGINS must not include credentials, paths, query, or fragment")
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


def _split_origins(value: str | Iterable[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        raw = [part for part in value.split(",") if part.strip()]
    else:
        raw = list(value)
    origins = []
    for item in raw:
        normalized = _normalize_origin(str(item))
        if normalized not in origins:
            origins.append(normalized)
    return tuple(origins)


def _validate_positive_int(value: int | None, default: int, name: str) -> int:
    candidate = default if value is None else value
    if isinstance(candidate, bool) or not isinstance(candidate, int):
        raise ValueError(f"{name} must be a positive integer")
    if candidate <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return candidate


def _validate_token(mode: str, token: str | None, *, allow_empty_remote: bool = False) -> str | None:
    clean = token.strip() if isinstance(token, str) and token.strip() else None
    if mode != "remote":
        return clean
    if clean is None:
        if allow_empty_remote:
            return None
        raise ValueError("LUMENX_ACCESS_TOKEN must be at least 32 bytes when LUMENX_ACCESS_MODE=remote")
    if len(clean.encode("utf-8")) < _MIN_TOKEN_BYTES:
        raise ValueError("LUMENX_ACCESS_TOKEN must be at least 32 bytes when LUMENX_ACCESS_MODE=remote")
    return clean


def _parse_bool_env(value: str | None) -> bool | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return None


def resolve_app_access_config(
    *,
    mode: str | None = None,
    token: str | None = None,
    allowed_origins: str | Iterable[str] | None = None,
    session_ttl_seconds: int | None = None,
    max_sessions: int | None = None,
    cookie_secure: bool | None = None,
    has_accounts: bool = False,
) -> AppAccessConfig:
    resolved_mode = _normalize_mode(mode if mode is not None else os.getenv("LUMENX_ACCESS_MODE"))
    resolved_token = _validate_token(
        resolved_mode,
        token if token is not None else os.getenv("LUMENX_ACCESS_TOKEN"),
        allow_empty_remote=has_accounts,
    )
    env_origins = os.getenv("LUMENX_ACCESS_ALLOWED_ORIGINS")
    if cookie_secure is None:
        env_cookie_secure = _parse_bool_env(os.getenv("LUMENX_ACCESS_COOKIE_SECURE"))
        resolved_cookie_secure = True if env_cookie_secure is None else env_cookie_secure
    else:
        resolved_cookie_secure = bool(cookie_secure)
    return AppAccessConfig(
        mode=resolved_mode,
        token=resolved_token,
        allowed_origins=_split_origins(allowed_origins if allowed_origins is not None else env_origins),
        session_ttl_seconds=_validate_positive_int(
            session_ttl_seconds,
            DEFAULT_SESSION_TTL_SECONDS,
            "LUMENX_ACCESS_SESSION_TTL_SECONDS",
        ),
        max_sessions=_validate_positive_int(
            max_sessions,
            DEFAULT_MAX_SESSIONS,
            "LUMENX_ACCESS_MAX_SESSIONS",
        ),
        cookie_secure=resolved_cookie_secure,
    )


def configure_app_access(
    state: AppAccessState,
    *,
    mode: str | None = None,
    token: str | None = None,
    allowed_origins: str | Iterable[str] | None = None,
    session_ttl_seconds: int | None = None,
    max_sessions: int | None = None,
    cookie_secure: bool | None = None,
    user_store: UserAccountStore | None = None,
    admin_username: str | None = None,
    admin_password: str | None = None,
) -> AppAccessConfig:
    effective_store = user_store if user_store is not None else state.user_store
    boot_user = admin_username if admin_username is not None else os.getenv("LUMENX_ADMIN_USERNAME")
    boot_pass = admin_password if admin_password is not None else os.getenv("LUMENX_ADMIN_PASSWORD")
    if effective_store is not None and boot_user and boot_pass:
        effective_store.ensure_bootstrap_admin(username=boot_user, password=boot_pass)
    has_accounts = bool(effective_store is not None and effective_store.has_enabled_users())
    config = resolve_app_access_config(
        mode=mode,
        token=token,
        allowed_origins=allowed_origins,
        session_ttl_seconds=session_ttl_seconds,
        max_sessions=max_sessions,
        cookie_secure=cookie_secure,
        has_accounts=has_accounts,
    )
    state.configure(config, user_store=effective_store)
    return config


def is_access_required(scope: Scope) -> bool:
    state = scope.get("app") and getattr(scope["app"].state, "app_access", None)
    return bool(state and state.config.auth_required)


def is_request_authenticated(scope: Scope) -> bool:
    state_obj = scope.get("state")
    if isinstance(state_obj, dict):
        return bool(state_obj.get("lumenx_authenticated"))
    return bool(getattr(state_obj, "lumenx_authenticated", False)) if state_obj is not None else False


def _header_map(scope: Scope) -> dict[str, str]:
    return {key.decode("latin1").lower(): value.decode("latin1") for key, value in scope.get("headers", [])}


def _cookies(headers: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in headers.get("cookie", "").split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def _client_ip(scope: Scope, headers: dict[str, str]) -> str:
    forwarded = headers.get("cf-connecting-ip") or headers.get("x-real-ip")
    if forwarded:
        return forwarded.strip()
    client = scope.get("client")
    return str(client[0]) if client else "unknown"


def _same_origin(scope: Scope) -> str:
    scheme = scope.get("scheme") or "http"
    server = scope.get("server") or ("testserver", 80)
    host, port = server[0], server[1]
    default = 443 if scheme == "https" else 80
    return f"{scheme}://{host}" if port == default else f"{scheme}://{host}:{port}"


def _request_origin(scope: Scope, headers: dict[str, str]) -> str:
    host = headers.get("host")
    if host:
        return f"{scope.get('scheme') or 'http'}://{host}".rstrip("/")
    return _same_origin(scope).rstrip("/")


def _parsed_origin(value: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(value.strip().rstrip("/"))
        parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    if parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return None
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", "")), parsed.hostname


def _origin_allowed(origin: str | None, scope: Scope, headers: dict[str, str], config: AppAccessConfig) -> bool:
    if not origin:
        return False
    parsed_origin = _parsed_origin(origin)
    if parsed_origin is None:
        return False
    normalized, origin_host = parsed_origin
    if normalized == _request_origin(scope, headers) or normalized in config.allowed_origins:
        return True
    if config.mode == "local":
        request_origin = _parsed_origin(_request_origin(scope, headers))
        if request_origin and origin_host == request_origin[1]:
            return True
    return False


def _is_public_static_path(path: str) -> bool:
    return path in {"/", "/favicon.ico"} or path == "/static" or path.startswith("/static/")


def _is_public_health(method: str, path: str) -> bool:
    return method in _SAFE_PUBLIC_METHODS and path == "/health"


def _is_login_path(method: str, path: str) -> bool:
    return method == "POST" and path == "/auth/session"


def _is_session_discovery(method: str, path: str) -> bool:
    return method == "GET" and path == "/auth/session"


def _is_logout_path(method: str, path: str) -> bool:
    return method == "DELETE" and path == "/auth/session"


def _is_change_password_path(method: str, path: str) -> bool:
    return method == "POST" and path == "/auth/change-password"


def _is_users_collection_path(path: str) -> bool:
    return path == "/auth/users"


def _extract_user_path_username(path: str) -> str | None:
    prefix = "/auth/users/"
    if not path.startswith(prefix):
        return None
    rest = path[len(prefix):]
    if not rest or "/" in rest:
        return None
    return rest


def _is_true_preflight(method: str, headers: dict[str, str]) -> bool:
    return method == "OPTIONS" and bool(headers.get("access-control-request-method"))


def _public_without_auth(method: str, path: str, headers: dict[str, str]) -> bool:
    return (
        _is_public_health(method, path)
        or _is_session_discovery(method, path)
        or _is_login_path(method, path)
        or _is_true_preflight(method, headers)
        or (method in _SAFE_PUBLIC_METHODS and _is_public_static_path(path))
    )


def _unauthorized(code: str = "access_required", detail: str = "Authentication required") -> JSONResponse:
    return JSONResponse({"code": code, "detail": detail}, status_code=401)


def _forbidden(code: str = "access_forbidden", detail: str = "Request is not allowed") -> JSONResponse:
    return JSONResponse({"code": code, "detail": detail}, status_code=403)


def _ok_session(
    auth_required: bool,
    authenticated: bool,
    *,
    auth_modes: list[str] | None = None,
    user: dict[str, str] | None = None,
) -> JSONResponse:
    payload: dict[str, object] = {
        "auth_required": auth_required,
        "authenticated": authenticated,
    }
    if auth_modes is not None:
        payload["auth_modes"] = auth_modes
    if user is not None or auth_required:
        payload["user"] = user
    return JSONResponse(payload)


def _mark_scope(
    scope: Scope,
    *,
    authenticated: bool,
    method: str | None = None,
    username: str | None = None,
    role: str | None = None,
) -> None:
    state_obj = scope.setdefault("state", {})
    if isinstance(state_obj, dict):
        state_obj["lumenx_authenticated"] = authenticated
        if method:
            state_obj["lumenx_auth_method"] = method
        if username is not None:
            state_obj["lumenx_username"] = username
        if role is not None:
            state_obj["lumenx_role"] = role
    else:
        setattr(state_obj, "lumenx_authenticated", authenticated)
        if method:
            setattr(state_obj, "lumenx_auth_method", method)
        if username is not None:
            setattr(state_obj, "lumenx_username", username)
        if role is not None:
            setattr(state_obj, "lumenx_role", role)


class LumenXAccessMiddleware:
    def __init__(self, app: ASGIApp, *, state: AppAccessState) -> None:
        self.app = app
        self.state = state

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        config = self.state.config
        method = str(scope.get("method") or "GET").upper()
        path = str(scope.get("path") or "/")
        headers = _header_map(scope)
        origin = headers.get("origin")

        if not config.auth_required:
            if _is_true_preflight(method, headers):
                response = Response(status_code=200 if _origin_allowed(origin, scope, headers, config) else 403)
                await self._send_response(scope, response, send, origin=origin)
                return
            if path == "/auth/session" and method in {"GET", "POST", "DELETE"}:
                await self._send_response(scope, _ok_session(False, True), send, origin=origin)
                return
            if _is_users_collection_path(path) or _extract_user_path_username(path) is not None or _is_change_password_path(method, path):
                await self._handle_auth_admin_route(
                    scope, receive, send, method=method, path=path, headers=headers, origin=origin,
                    is_admin=True, actor_username=None, current_sid=None,
                )
                return
            await self._call_app(scope, receive, send, origin=origin)
            return

        fetch_site = headers.get("sec-fetch-site")
        authed, auth_method, session_entry, current_sid = self._authenticate(headers)
        if authed:
            _mark_scope(
                scope,
                authenticated=True,
                method=auth_method,
                username=session_entry.username if session_entry else None,
                role=session_entry.role if session_entry else "admin",
            )
        else:
            _mark_scope(scope, authenticated=False)

        if _is_true_preflight(method, headers):
            response = Response(status_code=200 if _origin_allowed(origin, scope, headers, config) else 403)
            await self._send_response(scope, response, send, origin=origin)
            return

        if fetch_site == "cross-site" and not _public_without_auth(method, path, headers):
            await self._send_response(scope, _forbidden("cross_site_request"), send, origin=origin)
            return

        if _is_session_discovery(method, path):
            user_info = self._resolve_session_user(session_entry) if authed else None
            await self._send_response(
                scope,
                _ok_session(True, authed, auth_modes=self.state.auth_modes(), user=user_info),
                send,
                origin=origin,
            )
            return

        if _is_login_path(method, path):
            await self._handle_login(scope, receive, send, headers=headers, origin=origin)
            return

        if _is_logout_path(method, path):
            if not authed:
                await self._send_response(scope, _unauthorized(), send, origin=origin)
                return
            if auth_method == "cookie" and not _origin_allowed(origin, scope, headers, config):
                await self._send_response(scope, _forbidden("bad_origin"), send, origin=origin)
                return
            self.state.revoke_session(current_sid)
            response = _ok_session(True, False, auth_modes=self.state.auth_modes(), user=None)
            response.delete_cookie(
                config.cookie_name,
                path="/",
                secure=config.cookie_secure,
                httponly=True,
                samesite="strict",
            )
            await self._send_response(scope, response, send, origin=origin)
            return

        if not authed:
            if _public_without_auth(method, path, headers):
                await self._call_app(scope, receive, send, origin=origin)
                return
            await self._send_response(scope, _unauthorized(), send, origin=origin)
            return

        if auth_method == "cookie" and method in _MUTATING_METHODS and not _origin_allowed(origin, scope, headers, config):
            await self._send_response(scope, _forbidden("bad_origin"), send, origin=origin)
            return

        if _is_users_collection_path(path) or _extract_user_path_username(path) is not None or _is_change_password_path(method, path):
            is_admin = bool(auth_method == "bearer" or (session_entry and session_entry.role == "admin"))
            actor = session_entry.username if session_entry else None
            await self._handle_auth_admin_route(
                scope, receive, send, method=method, path=path, headers=headers, origin=origin,
                is_admin=is_admin, actor_username=actor, current_sid=current_sid,
            )
            return

        await self._call_app(scope, receive, send, origin=origin)

    def _resolve_session_user(self, entry: SessionEntry | None) -> dict[str, str] | None:
        if entry is None:
            return None
        if entry.username and self.state.user_store is not None:
            found = self.state.user_store.get_user(entry.username)
            if found is not None and not found.disabled:
                return found.to_session_dict()
        if entry.auth_mode == "token":
            return {"username": "token", "display_name": "Access Token", "role": "admin"}
        return None

    def _authenticate(self, headers: dict[str, str]) -> tuple[bool, str | None, SessionEntry | None, str | None]:
        token = self.state.config.token or ""
        authorization = headers.get("authorization") or ""
        if authorization:
            if not token:
                return False, None, None, None
            scheme, _, value = authorization.partition(" ")
            if scheme.lower() != "bearer" or not value or not _constant_time_equal(value, token):
                return False, None, None, None
            return True, "bearer", SessionEntry(expires_at=time.time() + 60, username=None, role="admin", auth_mode="token"), None
        sid = _cookies(headers).get(self.state.config.cookie_name)
        entry = self.state.get_session(sid)
        if entry is None:
            return False, None, None, None
        # Re-check disabled/deleted status for account sessions immediately.
        if entry.auth_mode == "account" and entry.username and self.state.user_store is not None:
            found = self.state.user_store.get_user(entry.username)
            if found is None or found.disabled:
                self.state.revoke_session(sid)
                return False, None, None, None
        return True, "cookie", entry, sid

    async def _read_json(self, receive: Receive) -> dict | None:
        chunks: list[bytes] = []
        size = 0
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > _MAX_LOGIN_BODY_BYTES:
                raise _BodyTooLarge
            chunks.append(chunk)
            more = bool(message.get("more_body", False))
        body = b"".join(chunks)
        if not body:
            return {}
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return None
        return payload if isinstance(payload, dict) else None

    async def _handle_login(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        *,
        headers: dict[str, str],
        origin: str | None,
    ) -> None:
        if not _origin_allowed(origin, scope, headers, self.state.config):
            await self._send_response(scope, _forbidden("bad_origin"), send, origin=origin)
            return
        ip_key = f"ip:{_client_ip(scope, headers)}"
        if self.state.is_rate_limited(ip_key):
            await self._send_response(
                scope,
                JSONResponse({"code": "rate_limited", "detail": "Too many failed login attempts. Try again later."}, status_code=429),
                send,
                origin=origin,
            )
            return
        try:
            payload = await self._read_json(receive)
        except _BodyTooLarge:
            await self._send_response(
                scope,
                JSONResponse({"code": "request_too_large", "detail": "Login request is too large"}, status_code=413),
                send,
                origin=origin,
            )
            return
        if payload is None:
            self.state.record_login_failure(ip_key)
            await self._send_response(scope, _unauthorized(), send, origin=origin)
            return

        username = payload.get("username")
        password = payload.get("password")
        provided_token = payload.get("token")

        entry_user: dict[str, str] | None = None
        if isinstance(username, str) and isinstance(password, str) and self.state.user_store is not None:
            user_key = f"user:{username.strip().lower()}"
            if self.state.is_rate_limited(user_key):
                await self._send_response(
                    scope,
                    JSONResponse({"code": "rate_limited", "detail": "Too many failed login attempts. Try again later."}, status_code=429),
                    send,
                    origin=origin,
                )
                return
            user = self.state.user_store.authenticate(username, password)
            if user is None:
                self.state.record_login_failure(ip_key)
                self.state.record_login_failure(user_key)
                await self._send_response(scope, _unauthorized("invalid_credentials", "Invalid username or password"), send, origin=origin)
                return
            self.state.clear_login_failures(ip_key)
            self.state.clear_login_failures(user_key)
            sid = self.state.create_session(username=user.username, role=user.role, auth_mode="account")
            entry_user = user.to_session_dict()
        elif isinstance(provided_token, str) and self.state.config.token:
            if not _constant_time_equal(provided_token, self.state.config.token):
                self.state.record_login_failure(ip_key)
                await self._send_response(scope, _unauthorized(), send, origin=origin)
                return
            self.state.clear_login_failures(ip_key)
            sid = self.state.create_session(username=None, role="admin", auth_mode="token")
            entry_user = {"username": "token", "display_name": "Access Token", "role": "admin"}
        else:
            self.state.record_login_failure(ip_key)
            await self._send_response(scope, _unauthorized(), send, origin=origin)
            return

        response = _ok_session(True, True, auth_modes=self.state.auth_modes(), user=entry_user)
        response.set_cookie(
            self.state.config.cookie_name,
            sid,
            max_age=self.state.config.session_ttl_seconds,
            httponly=True,
            secure=self.state.config.cookie_secure,
            samesite="strict",
            path="/",
        )
        await self._send_response(scope, response, send, origin=origin)

    async def _handle_auth_admin_route(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        *,
        method: str,
        path: str,
        headers: dict[str, str],
        origin: str | None,
        is_admin: bool,
        actor_username: str | None,
        current_sid: str | None,
    ) -> None:
        store = self.state.user_store
        if store is None:
            await self._send_response(
                scope,
                JSONResponse({"code": "accounts_unavailable", "detail": "User account store is not configured"}, status_code=503),
                send,
                origin=origin,
            )
            return

        try:
            if _is_change_password_path(method, path):
                if not actor_username:
                    await self._send_response(
                        scope,
                        JSONResponse({"code": "account_session_required", "detail": "Sign in with a user account to change password"}, status_code=400),
                        send,
                        origin=origin,
                    )
                    return
                payload = await self._read_json(receive)
                if not payload:
                    await self._send_response(scope, JSONResponse({"code": "invalid_payload", "detail": "Invalid JSON body"}, status_code=422), send, origin=origin)
                    return
                store.change_own_password(
                    actor_username,
                    current_password=str(payload.get("current_password") or ""),
                    new_password=str(payload.get("new_password") or ""),
                )
                self.state.revoke_user_sessions(actor_username, except_sid=current_sid)
                await self._send_response(scope, JSONResponse({"ok": True}), send, origin=origin)
                return

            if not is_admin:
                await self._send_response(scope, _forbidden("admin_required", "Admin role required"), send, origin=origin)
                return

            if _is_users_collection_path(path):
                if method == "GET":
                    await self._send_response(scope, JSONResponse({"items": store.list_users()}), send, origin=origin)
                    return
                if method == "POST":
                    payload = await self._read_json(receive)
                    if not payload:
                        await self._send_response(scope, JSONResponse({"code": "invalid_payload", "detail": "Invalid JSON body"}, status_code=422), send, origin=origin)
                        return
                    user = store.create_user(
                        username=str(payload.get("username") or ""),
                        password=str(payload.get("password") or ""),
                        display_name=payload.get("display_name") if isinstance(payload.get("display_name"), str) else None,
                        role=str(payload.get("role") or "member"),
                        disabled=bool(payload.get("disabled", False)),
                    )
                    await self._send_response(scope, JSONResponse(user, status_code=201), send, origin=origin)
                    return

            target_username = _extract_user_path_username(path)
            if target_username is not None:
                if method == "PATCH":
                    payload = await self._read_json(receive)
                    if payload is None:
                        await self._send_response(scope, JSONResponse({"code": "invalid_payload", "detail": "Invalid JSON body"}, status_code=422), send, origin=origin)
                        return
                    user, should_revoke = store.update_user(
                        target_username,
                        display_name=payload.get("display_name") if isinstance(payload.get("display_name"), str) else None,
                        role=payload.get("role") if isinstance(payload.get("role"), str) else None,
                        disabled=payload.get("disabled") if isinstance(payload.get("disabled"), bool) else None,
                        password=payload.get("password") if isinstance(payload.get("password"), str) and payload.get("password") else None,
                    )
                    if should_revoke:
                        self.state.revoke_user_sessions(target_username)
                    await self._send_response(scope, JSONResponse(user), send, origin=origin)
                    return
                if method == "DELETE":
                    store.delete_user(target_username, actor_username=actor_username)
                    self.state.revoke_user_sessions(target_username)
                    await self._send_response(scope, JSONResponse({"ok": True, "deleted": target_username.lower()}), send, origin=origin)
                    return

            await self._send_response(scope, JSONResponse({"code": "method_not_allowed", "detail": "Method not allowed"}, status_code=405), send, origin=origin)
        except _BodyTooLarge:
            await self._send_response(scope, JSONResponse({"code": "request_too_large", "detail": "Request body too large"}, status_code=413), send, origin=origin)
        except UserAccountError as exc:
            await self._send_response(scope, JSONResponse({"code": exc.code, "detail": str(exc)}, status_code=exc.status_code), send, origin=origin)

    async def _call_app(self, scope: Scope, receive: Receive, send: Send, *, origin: str | None) -> None:
        async def wrapped_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                self._apply_cors(scope, message, origin)
            await send(message)

        await self.app(scope, receive, wrapped_send)

    async def _send_response(self, scope: Scope, response: Response, send: Send, *, origin: str | None) -> None:
        async def wrapped_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                self._apply_cors(scope, message, origin)
            await send(message)

        await response(scope, self._empty_receive, wrapped_send)

    async def _empty_receive(self) -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    def _apply_cors(self, scope: Scope, message: Message, origin: str | None) -> None:
        headers = MutableHeaders(scope=message)
        for key in (
            "access-control-allow-origin",
            "access-control-allow-credentials",
            "access-control-allow-methods",
            "access-control-allow-headers",
            "access-control-expose-headers",
        ):
            if key in headers:
                del headers[key]
        request_headers = _header_map(scope)
        path = str(scope.get("path") or "/")
        if self.state.config.auth_required or path.startswith("/auth/"):
            headers["Cache-Control"] = "no-store"
            headers["Pragma"] = "no-cache"
        if origin and _origin_allowed(origin, scope, request_headers, self.state.config):
            requested_headers = request_headers.get("access-control-request-headers") or _CORS_HEADERS
            headers["Access-Control-Allow-Origin"] = origin.rstrip("/")
            headers["Access-Control-Allow-Credentials"] = "true"
            headers["Access-Control-Allow-Methods"] = _CORS_METHODS
            headers["Access-Control-Allow-Headers"] = requested_headers
            headers["Access-Control-Expose-Headers"] = _EXPOSE_HEADERS
            headers.add_vary_header("Origin")
