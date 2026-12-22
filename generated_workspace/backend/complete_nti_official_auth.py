"""Working Authentication, Registration, RBAC & Profile API for complete_nti_official."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/auth", tags=["complete_nti_official-auth"])

# In-memory fallback store (used only when SQL Server is not configured)
_USERS_BY_EMAIL: dict[str, dict[str, Any]] = {}
_SESSIONS: dict[str, str] = {}


def _get_sql_manager():
    try:
        from src.db.sqlserver import SQLServerManager
        mgr = SQLServerManager()
        if mgr.settings.has_sqlserver_config:
            return mgr
    except Exception:
        pass
    return None


def _ensure_users_table(mgr) -> None:
    mgr.execute_parameterized(
        """
        IF OBJECT_ID(N'dbo.portal_users', N'U') IS NULL
        BEGIN
            CREATE TABLE dbo.portal_users (
                id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
                full_name NVARCHAR(120) NOT NULL,
                email NVARCHAR(160) NOT NULL UNIQUE,
                phone NVARCHAR(40) NOT NULL DEFAULT N'',
                track_interest NVARCHAR(80) NOT NULL DEFAULT N'General',
                bio NVARCHAR(MAX) NOT NULL DEFAULT N'',
                role NVARCHAR(32) NOT NULL DEFAULT N'student',
                password_salt NVARCHAR(64) NOT NULL,
                password_hash NVARCHAR(128) NOT NULL,
                created_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME()
            );
        END;
        """
    )


def _load_user_by_email(email: str) -> dict[str, Any] | None:
    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            rows = mgr.execute_parameterized(
                "SELECT id, full_name, email, phone, track_interest, bio, role, password_salt, password_hash, created_at "
                "FROM dbo.portal_users WHERE email = :email",
                {"email": email},
            )
            if rows:
                r = rows[0]
                return {
                    "id": int(r["id"]),
                    "full_name": r["full_name"],
                    "email": r["email"],
                    "phone": r["phone"],
                    "track_interest": r["track_interest"],
                    "bio": r["bio"],
                    "role": r["role"],
                    "salt": r["password_salt"],
                    "password_hash": r["password_hash"],
                    "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
                }
            return None
        except Exception:
            pass
    return _USERS_BY_EMAIL.get(email)


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    phone: str = Field(default="", max_length=40)
    track_interest: str = Field(default="General", max_length=80)
    role: str = Field(default="student")


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    track_interest: str | None = None
    bio: str | None = None


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        100_000,
    ).hex()
    return actual_salt, digest


def verify_password(password: str, salt: str, expected_digest: str) -> bool:
    _, actual_digest = hash_password(password, salt=salt)
    return hmac.compare_digest(actual_digest, expected_digest)


def issue_token(email: str) -> str:
    secret = os.getenv("AUTH_SECRET_KEY", "dev-session-secret")
    nonce = secrets.token_hex(16)
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{email}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    token = f"{nonce}.{sig}"
    _SESSIONS[token] = email
    return token


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user["phone"],
        "track_interest": user["track_interest"],
        "bio": user.get("bio", ""),
        "role": user["role"],
        "created_at": user["created_at"],
    }


def get_current_user(authorization: str | None) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    email = _SESSIONS.get(token)
    user = _load_user_by_email(email) if email else None
    if not email or user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    return user


@router.post("/register")
def register(payload: RegisterRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if _load_user_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    salt, digest = hash_password(payload.password)
    role = payload.role if payload.role in {"student", "admin"} else "student"
    full_name = payload.full_name.strip()
    phone = payload.phone.strip()
    track_interest = payload.track_interest.strip() or "General"

    user: dict[str, Any] | None = None
    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            mgr.execute_parameterized(
                """
                INSERT INTO dbo.portal_users
                    (full_name, email, phone, track_interest, bio, role, password_salt, password_hash)
                VALUES
                    (:full_name, :email, :phone, :track_interest, N'', :role, :salt, :password_hash)
                """,
                {
                    "full_name": full_name,
                    "email": email,
                    "phone": phone,
                    "track_interest": track_interest,
                    "role": role,
                    "salt": salt,
                    "password_hash": digest,
                },
            )
            user = _load_user_by_email(email)
        except Exception:
            user = None

    if user is None:
        user = {
            "id": len(_USERS_BY_EMAIL) + 1,
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "track_interest": track_interest,
            "bio": "",
            "role": role,
            "salt": salt,
            "password_hash": digest,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _USERS_BY_EMAIL[email] = user

    token = issue_token(email)
    return {
        "message": "Account registered successfully.",
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user(user),
    }


@router.post("/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = _load_user_by_email(email)
    if not user or not verify_password(payload.password, user["salt"], user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = issue_token(email)
    return {
        "message": "Logged in successfully.",
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user(user),
    }


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)) -> dict[str, str]:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        _SESSIONS.pop(token, None)
    return {"message": "Logged out successfully."}


@router.get("/me")
def read_profile(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    return {"user": _public_user(user)}


@router.put("/me")
def update_profile(
    payload: ProfileUpdateRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    user = get_current_user(authorization)
    if payload.full_name is not None and payload.full_name.strip():
        user["full_name"] = payload.full_name.strip()
    if payload.phone is not None:
        user["phone"] = payload.phone.strip()
    if payload.track_interest is not None:
        user["track_interest"] = payload.track_interest.strip()
    if payload.bio is not None:
        user["bio"] = payload.bio.strip()

    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            mgr.execute_parameterized(
                """
                UPDATE dbo.portal_users
                SET full_name = :full_name, phone = :phone, track_interest = :track_interest, bio = :bio
                WHERE email = :email
                """,
                {
                    "full_name": user["full_name"],
                    "phone": user["phone"],
                    "track_interest": user["track_interest"],
                    "bio": user["bio"],
                    "email": user["email"],
                },
            )
        except Exception:
            pass

    if user["email"] in _USERS_BY_EMAIL:
        _USERS_BY_EMAIL[user["email"]] = user
    return {"message": "Profile updated successfully.", "user": _public_user(user)}
