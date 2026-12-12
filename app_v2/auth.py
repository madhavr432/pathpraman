"""Local bearer-token authentication and run-scoped RBAC for app_v2.

Default behavior is fail-closed: if no provisioned token file exists (or no active
principals are configured) and explicit loopback demo mode is off, all protected
endpoints reject requests.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

Role = str
VALID_ROLES = frozenset({"admin", "reviewer", "ingestion", "service", "read-only"})
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


@dataclass(frozen=True)
class Principal:
    principal_id: str
    role: Role
    run_ids: frozenset[str]
    token_id: str
    is_demo: bool = False

    def allows_run(self, run_id: str) -> bool:
        return "*" in self.run_ids or run_id in self.run_ids


def _hash_secret(secret: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        secret.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )


def create_token_record(
    *,
    principal_id: str,
    role: str,
    run_ids: Iterable[str],
    disabled: bool = False,
) -> tuple[dict, str]:
    """Generate a high-entropy bearer token and its scrypt-hashed record.

    Returns (record_dict, plaintext_token). The plaintext token is never stored
    in record_dict.
    """
    pid = principal_id.strip()
    if not pid:
        raise ValueError("principal_id must be nonempty")
    if role not in VALID_ROLES:
        raise ValueError(f"Unsupported role: {role}")
    normalized_runs = sorted({r.strip() for r in run_ids if r and r.strip()})
    if not normalized_runs:
        raise ValueError("At least one assigned run_id (or '*') is required")

    token_id = "tok_" + secrets.token_hex(6)
    secret = secrets.token_urlsafe(32)
    salt = secrets.token_bytes(16)
    digest = _hash_secret(secret, salt)

    record = {
        "token_id": token_id,
        "principal_id": pid,
        "role": role,
        "run_ids": normalized_runs,
        "salt_b64": base64.b64encode(salt).decode("ascii"),
        "hash_b64": base64.b64encode(digest).decode("ascii"),
        "disabled": bool(disabled),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return record, f"{token_id}.{secret}"


class TokenAuthStore:
    """Loads provisioned hashed tokens from disk and verifies bearer tokens."""

    def __init__(self, auth_file: str | Path | None) -> None:
        self._path = Path(auth_file) if auth_file else None
        self._lock = threading.Lock()
        self._records: dict[str, dict] = {}
        self._load_error: str | None = None
        self.reload()

    def issue_token(
        self,
        *,
        principal_id: str,
        role: str = "admin",
        run_ids: Iterable[str] = ("*",),
    ) -> str:
        """Create, persist, and activate a new bearer token for a principal."""
        if self._path is None:
            raise RuntimeError("Token auth store has no backing file")
        record, plaintext = create_token_record(
            principal_id=principal_id,
            role=role,
            run_ids=run_ids,
        )
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tokens: list[dict] = []
            if self._path.is_file():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict) and isinstance(raw.get("tokens"), list):
                        tokens = list(raw["tokens"])
                except (OSError, json.JSONDecodeError):
                    tokens = []
            tokens.append(record)
            self._path.write_text(
                json.dumps({"tokens": tokens}, indent=2) + "\n",
                encoding="utf-8",
            )
            self.reload()
        return plaintext

    def reload(self) -> None:
        self._records = {}
        self._load_error = None
        if self._path is None or not self._path.is_file():
            self._load_error = "Auth configuration file is missing"
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._load_error = "Auth configuration could not be loaded"
            return
        tokens = raw.get("tokens") if isinstance(raw, dict) else None
        if not isinstance(tokens, list):
            self._load_error = "Auth configuration missing tokens list"
            return

        loaded: dict[str, dict] = {}
        for item in tokens:
            if not isinstance(item, dict):
                continue
            tid = item.get("token_id")
            pid = item.get("principal_id")
            role = item.get("role")
            runs = item.get("run_ids")
            salt_b64 = item.get("salt_b64")
            hash_b64 = item.get("hash_b64")
            if (
                not isinstance(tid, str)
                or not tid
                or not isinstance(pid, str)
                or not pid.strip()
                or role not in VALID_ROLES
                or not isinstance(runs, list)
                or not runs
                or not isinstance(salt_b64, str)
                or not isinstance(hash_b64, str)
            ):
                continue
            try:
                salt = base64.b64decode(salt_b64.encode("ascii"), validate=True)
                digest = base64.b64decode(hash_b64.encode("ascii"), validate=True)
            except Exception:
                continue
            loaded[tid] = {
                "token_id": tid,
                "principal_id": pid.strip(),
                "role": role,
                "run_ids": frozenset(str(r).strip() for r in runs if str(r).strip()),
                "salt": salt,
                "hash": digest,
                "disabled": bool(item.get("disabled", False)),
            }
        self._records = loaded

    @property
    def is_configured(self) -> bool:
        return any(not rec["disabled"] for rec in self._records.values())

    def verify_bearer(self, bearer_token: str) -> Principal | None:
        """Verify '<token_id>.<secret>' using scrypt and constant-time comparison."""
        if "." not in bearer_token:
            return None
        token_id, secret = bearer_token.split(".", 1)
        if not token_id or not secret:
            return None
        rec = self._records.get(token_id)
        if rec is None or rec["disabled"]:
            # Perform dummy hash work to reduce timing distinction on unknown token IDs.
            _hash_secret(secret, b"\x00" * 16)
            return None
        candidate = _hash_secret(secret, rec["salt"])
        if not hmac.compare_digest(candidate, rec["hash"]):
            return None
        return Principal(
            principal_id=rec["principal_id"],
            role=rec["role"],
            run_ids=rec["run_ids"],
            token_id=rec["token_id"],
            is_demo=False,
        )


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserAccountStore:
    """File-backed email + scrypt-password user store for local Sign Up / Sign In."""

    def __init__(self, users_file: str | Path) -> None:
        self._path = Path(users_file)
        self._lock = threading.Lock()

    def _read_users(self) -> dict[str, dict]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        users = raw.get("users") if isinstance(raw, dict) else None
        if not isinstance(users, dict):
            return {}
        return dict(users)

    def _write_users(self, users: dict[str, dict]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps({"users": users}, indent=2) + "\n",
            encoding="utf-8",
        )

    def register_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str = "",
        role: str = "admin",
    ) -> dict[str, str]:
        normalized_email = email.strip().lower()
        if not _EMAIL_RE.match(normalized_email):
            raise ValueError("Enter a valid email address.")
        if len(password) < 8:
            raise ValueError("Password must be at least 8 characters.")
        if role not in VALID_ROLES:
            raise ValueError(f"Unsupported role: {role}")

        salt = secrets.token_bytes(16)
        digest = _hash_secret(password, salt)
        with self._lock:
            users = self._read_users()
            if normalized_email in users:
                raise FileExistsError("An account with this email already exists.")
            users[normalized_email] = {
                "email": normalized_email,
                "full_name": full_name.strip(),
                "role": role,
                "salt_b64": base64.b64encode(salt).decode("ascii"),
                "hash_b64": base64.b64encode(digest).decode("ascii"),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._write_users(users)
        return {
            "email": normalized_email,
            "full_name": full_name.strip(),
            "role": role,
        }

    def authenticate(self, *, email: str, password: str) -> dict[str, str] | None:
        normalized_email = email.strip().lower()
        if not normalized_email or not password:
            return None
        with self._lock:
            users = self._read_users()
        rec = users.get(normalized_email)
        if not isinstance(rec, dict):
            _hash_secret(password, b"\x00" * 16)
            return None
        try:
            salt = base64.b64decode(str(rec.get("salt_b64", "")).encode("ascii"), validate=True)
            expected = base64.b64decode(str(rec.get("hash_b64", "")).encode("ascii"), validate=True)
        except Exception:
            return None
        candidate = _hash_secret(password, salt)
        if not hmac.compare_digest(candidate, expected):
            return None
        return {
            "email": str(rec.get("email", normalized_email)),
            "full_name": str(rec.get("full_name", "")),
            "role": str(rec.get("role", "admin")),
        }
