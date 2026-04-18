"""JWT + password hashing. Separate secrets for user and admin scopes."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal, TYPE_CHECKING

import bcrypt as _bcrypt
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from pydantic import BaseModel

from app.core.config import settings

if TYPE_CHECKING:  # avoid import cycles at runtime
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.db.models import RefreshToken, User

Scope = Literal["user", "admin"]

# ---- Password policy -------------------------------------------------------

# Small, inline weak-password list (extend in future via file/db).
_WEAK_PASSWORDS: frozenset[str] = frozenset({
    "password", "password1", "password12", "password123", "password1234",
    "passw0rd", "passw0rd1", "passw0rd123",
    "12345678", "123456789", "1234567890", "1234567891",
    "qwerty12", "qwerty123", "qwertyui", "qwertyuiop",
    "admin1234", "admin12345", "administrator",
    "welcome12", "welcome123", "welcome1234",
    "letmein123", "letmein1234",
    "iloveyou1", "iloveyou12",
    "monkey123", "dragon123", "football1", "baseball1",
    "abcd1234", "abcdef12", "abcdefg1",
    "test1234", "test12345", "testing123",
    "changeme1", "changeme12", "changeme123",
    "summer2024", "summer2025", "winter2024", "winter2025",
    "spring2024", "autumn2024",
    "p@ssw0rd1", "p@ssword1", "p@ssword12",
    "Qwerty123", "Password1", "Password12", "Password123",
})

# Minimum length per ASVS L1 (10+ chars); also require letter + digit.
_MIN_PASSWORD_LEN = 10


class PasswordPolicyError(ValueError):
    """Raised when a password fails the policy check."""


def validate_password_policy(password: str) -> None:
    """Raise ``PasswordPolicyError`` if the password is too weak."""
    if not isinstance(password, str):
        raise PasswordPolicyError("Password must be a string.")
    if len(password) < _MIN_PASSWORD_LEN:
        raise PasswordPolicyError(
            f"Password must be at least {_MIN_PASSWORD_LEN} characters."
        )
    if not any(c.isalpha() for c in password):
        raise PasswordPolicyError("Password must contain at least one letter.")
    if not any(c.isdigit() for c in password):
        raise PasswordPolicyError("Password must contain at least one digit.")
    if password.lower() in _WEAK_PASSWORDS or password in _WEAK_PASSWORDS:
        raise PasswordPolicyError("Password is on the weak-password blocklist.")


class TokenPayload(BaseModel):
    sub: str
    scope: Scope
    exp: int


# ---- Passwords --------------------------------------------------------------

def hash_password(password: str) -> str:
    """bcrypt, with an app-level salt peppered in to match legacy behavior."""
    peppered = _pepper(password).encode()
    return _bcrypt.hashpw(peppered, _bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, stored_hash: str) -> bool:
    peppered = _pepper(password).encode()
    return _bcrypt.checkpw(peppered, stored_hash.encode())


def _pepper(password: str) -> str:
    return hmac.new(
        settings.password_salt.encode(),
        password.encode(),
        hashlib.sha256,
    ).hexdigest()


# ---- JWT --------------------------------------------------------------------

def _secret_for(scope: Scope) -> str:
    return settings.jwt_admin_secret if scope == "admin" else settings.jwt_secret


def create_access_token(subject: str, scope: Scope) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_ttl_min)
    payload = {"sub": subject, "scope": scope, "exp": int(expire.timestamp())}
    return jwt.encode(payload, _secret_for(scope), algorithm=settings.jwt_algo)


def decode_token(token: str, expected_scope: Scope) -> TokenPayload:
    try:
        data = jwt.decode(token, _secret_for(expected_scope), algorithms=[settings.jwt_algo])
    except JWTError as exc:
        raise ValueError(f"Invalid token: {exc}") from exc
    if data.get("scope") != expected_scope:
        raise ValueError("Token scope mismatch")
    return TokenPayload(**data)


# ---- Symmetric encryption for stored API keys ------------------------------

def _fernet() -> Fernet:
    return Fernet(settings.fernet_key.encode())


def encrypt_secret(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode())


def decrypt_secret(ciphertext: bytes) -> str:
    return _fernet().decrypt(ciphertext).decode()


def mask_key(plaintext: str) -> str:
    if len(plaintext) <= 4:
        return "****"
    return "****" + plaintext[-4:]


# ---- Account lockout -------------------------------------------------------

_LOCKOUT_THRESHOLD = 5
_LOCKOUT_MINUTES = 15


def is_locked(user: "User") -> bool:
    lu = getattr(user, "locked_until", None)
    if lu is None:
        return False
    return lu > datetime.now(timezone.utc)


async def register_failed_login(session: "AsyncSession", user: "User") -> None:
    """Increment the user's failed-login counter and set ``locked_until``
    once the threshold is exceeded. Caller is expected to commit.
    """
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= _LOCKOUT_THRESHOLD:
        user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=_LOCKOUT_MINUTES)
    session.add(user)
    await session.flush()


async def clear_failed_login(session: "AsyncSession", user: "User") -> None:
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = datetime.now(timezone.utc)
    session.add(user)
    await session.flush()


# ---- Refresh tokens --------------------------------------------------------

_REFRESH_TTL_DAYS = 14
_REFRESH_BYTES = 48  # 48 raw bytes -> 64-char urlsafe base64 string


def _hash_refresh(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


async def create_refresh_token(
    session: "AsyncSession",
    user: "User",
    scope: Scope = "user",
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[str, "RefreshToken"]:
    """Mint a new refresh token. Returns (plaintext_token, orm_row).
    Only the SHA-256 hash is persisted.
    """
    from app.db.models import RefreshToken  # noqa: PLC0415

    plaintext = secrets.token_urlsafe(_REFRESH_BYTES)
    row = RefreshToken(
        user_id=user.id,
        token_hash=_hash_refresh(plaintext),
        scope=scope,
        expires_at=datetime.now(timezone.utc) + timedelta(days=_REFRESH_TTL_DAYS),
        user_agent=(user_agent or "")[:256] or None,
        ip=(ip or "")[:64] or None,
    )
    session.add(row)
    await session.flush()
    return plaintext, row


async def _load_refresh_by_plain(
    session: "AsyncSession", plaintext: str,
) -> "RefreshToken | None":
    from sqlalchemy import select  # noqa: PLC0415
    from app.db.models import RefreshToken  # noqa: PLC0415

    digest = _hash_refresh(plaintext)
    return (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == digest))
    ).scalar_one_or_none()


async def rotate_refresh_token(
    session: "AsyncSession",
    plaintext: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[str, "RefreshToken", "User"]:
    """Rotate a presented refresh token. Reuse detection: if the presented
    token was already revoked, revoke the entire family for the user.
    Returns (new_plaintext, new_row, user).
    """
    from sqlalchemy import select, update  # noqa: PLC0415
    from app.db.models import RefreshToken, User  # noqa: PLC0415

    row = await _load_refresh_by_plain(session, plaintext)
    if row is None:
        raise ValueError("Unknown refresh token")

    now = datetime.now(timezone.utc)
    if row.expires_at <= now:
        raise ValueError("Refresh token expired")

    if row.revoked_at is not None:
        # Token reuse detected -> revoke the whole family.
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        raise ValueError("Refresh token reuse detected; family revoked")

    user = (
        await session.execute(select(User).where(User.id == row.user_id))
    ).scalar_one_or_none()
    if user is None:
        raise ValueError("User no longer exists")

    new_plain, new_row = await create_refresh_token(
        session, user, scope=row.scope, user_agent=user_agent, ip=ip,
    )
    row.revoked_at = now
    # flush new_row so replaced_by_id can reference it
    await session.flush()
    row.replaced_by_id = new_row.id
    session.add(row)
    return new_plain, new_row, user


async def revoke_refresh_token(session: "AsyncSession", plaintext: str) -> bool:
    row = await _load_refresh_by_plain(session, plaintext)
    if row is None or row.revoked_at is not None:
        return False
    row.revoked_at = datetime.now(timezone.utc)
    session.add(row)
    return True


async def revoke_all_user_refresh_tokens(session: "AsyncSession", user_id) -> int:
    from sqlalchemy import update  # noqa: PLC0415
    from app.db.models import RefreshToken  # noqa: PLC0415

    result = await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    return result.rowcount or 0
