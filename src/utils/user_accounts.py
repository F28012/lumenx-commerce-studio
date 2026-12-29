"""Neutral file-backed user account store for LumenX multi-user login.

Uses Python standard-library ``hashlib.scrypt`` for password hashing with
per-user random salts and constant-time comparison. Intentionally lives in
``src/utils`` so it has zero dependencies on any product app domain.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
from typing import Any


_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
_VALID_ROLES = frozenset({"admin", "member"})
_MIN_PASSWORD_BYTES = 8
_MAX_PASSWORD_BYTES = 1024
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCHEMA_VERSION = 1


class UserAccountError(ValueError):
    """Domain validation error for account operations."""

    def __init__(self, message: str, *, code: str = "invalid_account_request", status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_username(raw: str | None) -> str:
    if not isinstance(raw, str):
        raise UserAccountError("Username must be a string", code="invalid_username", status_code=422)
    value = raw.strip().lower()
    if not _USERNAME_RE.match(value):
        raise UserAccountError(
            "Username must be 3-32 characters using lowercase letters, digits, '.', '_' or '-'.",
            code="invalid_username",
            status_code=422,
        )
    return value


def validate_password(raw: str | None) -> str:
    if not isinstance(raw, str):
        raise UserAccountError("Password must be a string", code="invalid_password", status_code=422)
    byte_len = len(raw.encode("utf-8"))
    if byte_len < _MIN_PASSWORD_BYTES:
        raise UserAccountError(
            f"Password must be at least {_MIN_PASSWORD_BYTES} bytes.",
            code="password_too_short",
            status_code=422,
        )
    if byte_len > _MAX_PASSWORD_BYTES:
        raise UserAccountError("Password is too long.", code="password_too_long", status_code=422)
    return raw


def normalize_role(raw: str | None, *, default: str = "member") -> str:
    value = (raw or default).strip().lower()
    if value not in _VALID_ROLES:
        raise UserAccountError("Role must be 'admin' or 'member'.", code="invalid_role", status_code=422)
    return value


def hash_password(password: str) -> str:
    clean = validate_password(password)
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        clean.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, encoded: str) -> bool:
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(actual, expected)


@dataclass(frozen=True)
class PublicUser:
    username: str
    display_name: str
    role: str
    disabled: bool
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "disabled": self.disabled,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_session_dict(self) -> dict[str, str]:
        return {
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
        }


def _to_public(record: dict[str, Any]) -> PublicUser:
    return PublicUser(
        username=str(record["username"]),
        display_name=str(record.get("display_name") or record["username"]),
        role=str(record.get("role") or "member"),
        disabled=bool(record.get("disabled", False)),
        created_at=str(record.get("created_at") or ""),
        updated_at=str(record.get("updated_at") or ""),
    )


class UserAccountStore:
    """Thread-safe atomic JSON store for LumenX user accounts."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self._lock = threading.RLock()

    def _read_unlocked(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        raw = self.path.read_text(encoding="utf-8")
        if not raw.strip():
            return {}
        payload = json.loads(raw)
        users = payload.get("users") if isinstance(payload, dict) else None
        if not isinstance(users, dict):
            raise UserAccountError("Account store file is corrupted", code="store_corrupt", status_code=500)
        return {str(k): dict(v) for k, v in users.items() if isinstance(v, dict)}

    def _write_unlocked(self, users: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema_version": _SCHEMA_VERSION, "users": users}
        serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".auth_users-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(serialized)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
            if os.name != "nt":
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
        finally:
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass

    def has_enabled_users(self) -> bool:
        with self._lock:
            users = self._read_unlocked()
            return any(not bool(item.get("disabled", False)) for item in users.values())

    def list_users(self) -> list[dict[str, Any]]:
        with self._lock:
            users = self._read_unlocked()
            items = [_to_public(users[key]).to_dict() for key in sorted(users.keys())]
            return items

    def get_user(self, username: str) -> PublicUser | None:
        try:
            clean = normalize_username(username)
        except UserAccountError:
            return None
        with self._lock:
            record = self._read_unlocked().get(clean)
            return _to_public(record) if record is not None else None

    def create_user(
        self,
        *,
        username: str,
        password: str,
        display_name: str | None = None,
        role: str = "member",
        disabled: bool = False,
    ) -> dict[str, Any]:
        clean_user = normalize_username(username)
        clean_role = normalize_role(role)
        clean_display = (display_name or clean_user).strip()[:64] or clean_user
        pw_hash = hash_password(password)
        now = _now_iso()
        with self._lock:
            users = self._read_unlocked()
            if clean_user in users:
                raise UserAccountError(
                    f"Account '{clean_user}' already exists.",
                    code="username_exists",
                    status_code=409,
                )
            record = {
                "username": clean_user,
                "display_name": clean_display,
                "role": clean_role,
                "disabled": bool(disabled),
                "password_hash": pw_hash,
                "created_at": now,
                "updated_at": now,
            }
            users[clean_user] = record
            self._write_unlocked(users)
            return _to_public(record).to_dict()

    def ensure_bootstrap_admin(self, *, username: str | None, password: str | None, display_name: str | None = None) -> bool:
        """Create the bootstrap admin account if both env values are present and username does not exist yet."""
        if not username or not password:
            return False
        clean_user = normalize_username(username)
        with self._lock:
            users = self._read_unlocked()
            if clean_user in users:
                return False
            self.create_user(
                username=clean_user,
                password=password,
                display_name=display_name or "Administrator",
                role="admin",
                disabled=False,
            )
            return True

    def authenticate(self, username: str, password: str) -> PublicUser | None:
        if not isinstance(username, str) or not isinstance(password, str):
            return None
        try:
            clean = normalize_username(username)
        except UserAccountError:
            # Perform dummy scrypt work to reduce username enumeration timing.
            hash_password("dummy-timing-guard")
            return None
        with self._lock:
            record = self._read_unlocked().get(clean)
        if record is None or bool(record.get("disabled", False)):
            hash_password("dummy-timing-guard")
            return None
        if not verify_password(password, str(record.get("password_hash") or "")):
            return None
        return _to_public(record)

    def _enabled_admin_count(self, users: dict[str, dict[str, Any]]) -> int:
        return sum(
            1
            for item in users.values()
            if item.get("role") == "admin" and not bool(item.get("disabled", False))
        )

    def update_user(
        self,
        username: str,
        *,
        display_name: str | None = None,
        role: str | None = None,
        disabled: bool | None = None,
        password: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Update an account; returns ``(public_dict, should_revoke_sessions)``."""
        clean_user = normalize_username(username)
        with self._lock:
            users = self._read_unlocked()
            record = users.get(clean_user)
            if record is None:
                raise UserAccountError("Account not found.", code="user_not_found", status_code=404)

            next_role = normalize_role(role) if role is not None else str(record.get("role") or "member")
            next_disabled = bool(disabled) if disabled is not None else bool(record.get("disabled", False))

            was_active_admin = record.get("role") == "admin" and not bool(record.get("disabled", False))
            will_be_active_admin = next_role == "admin" and not next_disabled
            if was_active_admin and not will_be_active_admin and self._enabled_admin_count(users) <= 1:
                raise UserAccountError(
                    "Cannot disable or demote the last active admin account.",
                    code="last_admin_required",
                    status_code=409,
                )

            revoke_sessions = False
            if display_name is not None:
                clean_display = display_name.strip()[:64] or clean_user
                record["display_name"] = clean_display
            if role is not None and role != record.get("role"):
                record["role"] = next_role
                revoke_sessions = True
            if disabled is not None and bool(disabled) != bool(record.get("disabled", False)):
                record["disabled"] = next_disabled
                if next_disabled:
                    revoke_sessions = True
            if password is not None:
                record["password_hash"] = hash_password(password)
                revoke_sessions = True
            record["updated_at"] = _now_iso()
            users[clean_user] = record
            self._write_unlocked(users)
            return _to_public(record).to_dict(), revoke_sessions

    def change_own_password(self, username: str, *, current_password: str, new_password: str) -> None:
        clean_user = normalize_username(username)
        validate_password(new_password)
        with self._lock:
            users = self._read_unlocked()
            record = users.get(clean_user)
            if record is None or bool(record.get("disabled", False)):
                raise UserAccountError("Account not found.", code="user_not_found", status_code=404)
            if not verify_password(current_password, str(record.get("password_hash") or "")):
                raise UserAccountError("Current password is incorrect.", code="invalid_credentials", status_code=401)
            record["password_hash"] = hash_password(new_password)
            record["updated_at"] = _now_iso()
            users[clean_user] = record
            self._write_unlocked(users)

    def delete_user(self, username: str, *, actor_username: str | None = None) -> None:
        clean_user = normalize_username(username)
        if actor_username and clean_user == actor_username.strip().lower():
            raise UserAccountError("Cannot delete your own active account.", code="cannot_delete_self", status_code=409)
        with self._lock:
            users = self._read_unlocked()
            record = users.get(clean_user)
            if record is None:
                raise UserAccountError("Account not found.", code="user_not_found", status_code=404)
            if record.get("role") == "admin" and not bool(record.get("disabled", False)):
                if self._enabled_admin_count(users) <= 1:
                    raise UserAccountError(
                        "Cannot delete the last active admin account.",
                        code="last_admin_required",
                        status_code=409,
                    )
            users.pop(clean_user, None)
            self._write_unlocked(users)


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Manage LumenX local user accounts.")
    parser.add_argument("--data-dir", type=Path, required=True, help="LumenX data root containing auth_users.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Create a user account")
    p_create.add_argument("--username", required=True)
    p_create.add_argument("--display-name")
    p_create.add_argument("--role", choices=("admin", "member"), default="member")
    p_create.add_argument("--password", help="If omitted, prompts interactively")

    sub.add_parser("list", help="List user accounts")

    p_reset = sub.add_parser("reset-password", help="Reset a user's password")
    p_reset.add_argument("--username", required=True)
    p_reset.add_argument("--password")

    p_toggle = sub.add_parser("set-disabled", help="Enable or disable a user")
    p_toggle.add_argument("--username", required=True)
    p_toggle.add_argument("--disabled", choices=("true", "false"), required=True)

    p_del = sub.add_parser("delete", help="Delete a user account")
    p_del.add_argument("--username", required=True)

    args = parser.parse_args()
    store = UserAccountStore(args.data_dir.expanduser().resolve() / "auth_users.json")

    if args.cmd == "create":
        pw = args.password or getpass.getpass("Password (min 8 chars): ")
        user = store.create_user(
            username=args.username,
            password=pw,
            display_name=args.display_name,
            role=args.role,
        )
        print(json.dumps(user, ensure_ascii=False, indent=2))
    elif args.cmd == "list":
        print(json.dumps(store.list_users(), ensure_ascii=False, indent=2))
    elif args.cmd == "reset-password":
        pw = args.password or getpass.getpass("New password (min 8 chars): ")
        user, _ = store.update_user(args.username, password=pw)
        print(json.dumps(user, ensure_ascii=False, indent=2))
    elif args.cmd == "set-disabled":
        user, _ = store.update_user(args.username, disabled=args.disabled == "true")
        print(json.dumps(user, ensure_ascii=False, indent=2))
    elif args.cmd == "delete":
        store.delete_user(args.username)
        print(json.dumps({"deleted": args.username}, ensure_ascii=False))


if __name__ == "__main__":
    _cli()
