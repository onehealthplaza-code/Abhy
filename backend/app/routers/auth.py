from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import STAFF_ROLES, Role, User, utcnow
from ..security import (
    COOKIE_NAME, client_ip, create_access_token, get_current_user, get_optional_user, hash_password, login_limiter,
    permissions_for, verify_password,
)
from ..serializers import user_out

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


def _session_response(response: Response, user: User) -> dict:
    token = create_access_token(user)
    s = get_settings()
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, secure=s.is_production, samesite="lax",
        max_age=s.access_token_minutes * 60, path="/",
    )
    return {"user": user_out(user), "permissions": permissions_for(user.role), "access_token": token,
            "is_staff": user.role in STAFF_ROLES}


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
    user.last_login_at = utcnow()
    audit(db, user, "auth.login", "user", user.id, request=request)
    db.commit()
    return _session_response(response, user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/session")
def session(user: User | None = Depends(get_optional_user)):
    """Like /me but returns 200 with null for anonymous visitors (used by the storefront on every page)."""
    if user is None:
        return None
    return {"user": user_out(user), "permissions": permissions_for(user.role), "is_staff": user.role in STAFF_ROLES}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_out(user), "permissions": permissions_for(user.role), "is_staff": user.role in STAFF_ROLES}
