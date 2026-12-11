from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import STAFF_ROLES, PasswordResetToken, Role, User, utcnow
from ..security import (
    COOKIE_NAME, client_ip, create_access_token, create_token, decode_token, decrypt_secret, encrypt_secret,
    get_current_user, get_optional_user, hash_password, login_limiter, mfa_limiter, new_totp_secret, permissions_for,
    reset_limiter, totp_step, totp_uri, verify_password,
)
from ..serializers import user_out
from ..services import email as mail

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(default="", max_length=200)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    marketing_opt_in: bool = False


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(max_length=128)


def session_payload(user: User) -> dict:
    staff = user.role in STAFF_ROLES
    return {"user": user_out(user), "permissions": permissions_for(user.role), "is_staff": staff,
            "mfa_setup_required": bool(staff and get_settings().require_staff_mfa and not user.mfa_enabled)}


def _session_response(response: Response, user: User) -> dict:
    token = create_access_token(user)
    s = get_settings()
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, secure=s.secure_cookies, samesite="lax",
        max_age=s.access_token_minutes * 60, path="/",
    )
    return {**session_payload(user), "access_token": token}


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(409, "An account with this email already exists")
    user = User(
        email=email, password_hash=hash_password(body.password), full_name=body.full_name.strip(),
        role=Role.customer, country=body.country.upper() if body.country else None,
        marketing_opt_in=body.marketing_opt_in,
    )
    db.add(user)
    db.flush()
    audit(db, user, "customer.register", "user", user.id, request=request)
    db.commit()
    return _session_response(response, user)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    login_limiter.check(f"{client_ip(request)}:{email}")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        audit(db, None, "auth.login_failed", "user", None, {"email": email}, request)
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    if user.mfa_enabled:
        # Password is correct but a second factor is still required: no session is issued yet.
        token = create_token({"typ": "mfa", "sub": str(user.id)}, timedelta(minutes=5))
        return {"mfa_required": True, "mfa_token": token}
    user.last_login_at = utcnow()
    audit(db, user, "auth.login", "user", user.id, request=request)
    db.commit()
    return _session_response(response, user)


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=20)  # 6-digit app code or a recovery code (xxxxxxxx-xxxxxxxx)


def _check_code(user: User | None, code: str) -> bool:
    """Accepts each authenticator code once: a code (or an older one) that was already used is refused,
    so a code seen over someone's shoulder or in a log can't be replayed within its validity window."""
    secret = decrypt_secret(user.mfa_secret_enc) if user and user.mfa_secret_enc else None
    step = totp_step(secret, code) if secret else None
    if step is None or (user.mfa_last_step is not None and step <= user.mfa_last_step):
        return False
    user.mfa_last_step = step
    return True


RECOVERY_CODE_COUNT = 10


def _norm_recovery(code: str) -> str:
    return code.strip().lower().replace("-", "").replace(" ", "")


def _new_recovery_codes(user: User) -> list[str]:
    """10 single-use codes, shown once; only their hashes are stored."""
    codes = [f"{secrets.token_hex(2)}{secrets.token_hex(2)}-{secrets.token_hex(2)}{secrets.token_hex(2)}" for _ in range(RECOVERY_CODE_COUNT)]
    user.mfa_recovery_hashes = [_hash_token(_norm_recovery(c)) for c in codes]
    return codes


def _use_recovery_code(user: User, code: str) -> bool:
    h = _hash_token(_norm_recovery(code))
    remaining = list(user.mfa_recovery_hashes or [])
    if h not in remaining:
        return False
    remaining.remove(h)
    user.mfa_recovery_hashes = remaining  # reassign so the JSON change is persisted
    return True


@router.post("/mfa/verify")
def mfa_verify(body: MfaLoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    data = decode_token(body.mfa_token, "mfa")
    mfa_limiter.check(f"user:{data['sub']}")
    user = db.get(User, int(data["sub"]))
    via = "app"
    ok = bool(user and user.is_active and user.mfa_enabled)
    if ok and not _check_code(user, body.code):
        ok, via = _use_recovery_code(user, body.code), "recovery_code"
    if not ok:
        audit(db, None, "auth.mfa_failed", "user", data["sub"], request=request)
        db.commit()
        raise HTTPException(401, "Invalid authentication code")
    user.last_login_at = utcnow()
    audit(db, user, "auth.login", "user", user.id, {"mfa": via,
          "recovery_codes_left": len(user.mfa_recovery_hashes or [])}, request)
    db.commit()
    out = _session_response(response, user)
    if via == "recovery_code":
        out["recovery_codes_left"] = len(user.mfa_recovery_hashes or [])
    return out


@router.post("/mfa/setup")
def mfa_setup(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.mfa_enabled:
        raise HTTPException(409, "Two-factor authentication is already enabled")
    secret = new_totp_secret()
    user.mfa_secret_enc = encrypt_secret(secret)
    user.mfa_last_step = None  # new secret: start the replay guard afresh
    db.commit()
    return {"secret": secret, "otpauth_uri": totp_uri(secret, user.email)}


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


@router.post("/mfa/enable")
def mfa_enable(body: CodeIn, request: Request, response: Response, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    mfa_limiter.check(f"user:{user.id}")
    if user.mfa_enabled:
        raise HTTPException(409, "Two-factor authentication is already enabled")
    if not _check_code(user, body.code):
        raise HTTPException(400, "That code is not valid. Check your authenticator app's clock and try again.")
    user.mfa_enabled = True
    codes = _new_recovery_codes(user)
    user.tokens_valid_after = utcnow()  # signs out other sessions
    audit(db, user, "auth.mfa_enabled", "user", user.id, request=request)
    db.commit()
    return {**_session_response(response, user), "recovery_codes": codes}


@router.post("/mfa/recovery-codes")
def regenerate_recovery_codes(body: CodeIn, request: Request, user: User = Depends(get_current_user),
                              db: Session = Depends(get_db)):
    """Replace all recovery codes (old ones stop working). Needs a current app code."""
    mfa_limiter.check(f"user:{user.id}")
    if not user.mfa_enabled or not _check_code(user, body.code):
        raise HTTPException(400, "That code is not valid")
    codes = _new_recovery_codes(user)
    audit(db, user, "auth.mfa_recovery_codes_regenerated", "user", user.id, request=request)
    db.commit()
    return {"recovery_codes": codes}


class MfaDisableIn(BaseModel):
    password: str = Field(max_length=128)
    code: str = Field(min_length=6, max_length=8)


@router.post("/mfa/disable")
def mfa_disable(body: MfaDisableIn, request: Request, response: Response, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    if user.role in STAFF_ROLES and get_settings().require_staff_mfa:
        raise HTTPException(403, "Two-factor authentication is mandatory for staff accounts")
    mfa_limiter.check(f"user:{user.id}")
    if not verify_password(body.password, user.password_hash) or not _check_code(user, body.code):
        raise HTTPException(400, "Password or code is incorrect")
    user.mfa_enabled, user.mfa_secret_enc, user.mfa_recovery_hashes = False, None, []
    user.tokens_valid_after = utcnow()
    audit(db, user, "auth.mfa_disabled", "user", user.id, request=request)
    db.commit()
    return _session_response(response, user)


# ---------------------------------------------------------------- passwords
class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@router.post("/password/forgot")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    reset_limiter.check(f"{client_ip(request)}:{email}")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user and user.is_active:
        token = secrets.token_urlsafe(32)
        minutes = get_settings().password_reset_minutes
        db.add(PasswordResetToken(user_id=user.id, token_hash=_hash_token(token),
                                  expires_at=utcnow() + timedelta(minutes=minutes)))
        audit(db, user, "auth.password_reset_requested", "user", user.id, request=request)
        db.commit()
        mail.password_reset(db, user.email, token, minutes)
    # Identical response whether or not the account exists (prevents account enumeration).
    return {"ok": True, "message": "If an account exists for that email, a reset link has been sent."}


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=128)


@router.post("/password/reset")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(body.token))
                    .with_for_update())
    if not row or row.used_at is not None or row.expires_at < utcnow():
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, row.user_id)
    user.password_hash = hash_password(body.password)
    user.tokens_valid_after = utcnow()  # every existing session is signed out
    row.used_at = utcnow()
    audit(db, user, "auth.password_reset", "user", user.id, request=request)
    db.commit()
    return {"ok": True, "message": "Password updated. Please sign in."}


class ChangeIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


@router.post("/password/change")
def change_password(body: ChangeIn, request: Request, response: Response, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    user.tokens_valid_after = utcnow()
    audit(db, user, "auth.password_change", "user", user.id, request=request)
    db.commit()
    return _session_response(response, user)  # fresh session for this device only


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/session")
def session(user: User | None = Depends(get_optional_user)):
    """Like /me but returns 200 with null for anonymous visitors (used by the storefront on every page)."""
    return session_payload(user) if user else None


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return session_payload(user)
