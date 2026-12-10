"""Authentication (bcrypt + signed JWT in an httpOnly cookie or Bearer header) and
role-based access control. The permission matrix is the single source of truth for RBAC."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import STAFF_ROLES, Role, User

COOKIE_NAME = "nexora_session"
ALGO = "HS256"

R = Role
PERMISSIONS: dict[str, set[Role]] = {
    "dashboard:read": {R.ceo, R.admin, R.finance},
    "products:read": set(STAFF_ROLES),
    "products:write": {R.ceo, R.admin, R.editor},
    "products:approve": {R.ceo, R.admin},
    "catalog:write": {R.ceo, R.admin, R.editor},
    "assets:write": {R.ceo, R.admin, R.editor, R.marketing},
    "assets:review": {R.ceo, R.admin, R.editor},
    "intel:write": {R.ceo, R.admin, R.editor, R.marketing},
    "orders:read": {R.ceo, R.admin, R.finance, R.support},
    "customers:read": {R.ceo, R.admin, R.support, R.marketing},
    "support:write": {R.ceo, R.admin, R.support},
    "refunds:approve": {R.ceo, R.finance},
    "finance:read": {R.ceo, R.admin, R.finance},
    "finance:write": {R.ceo, R.finance},
    "marketing:write": {R.ceo, R.admin, R.marketing},
    "marketing:approve": {R.ceo, R.admin},
    "calendar:write": set(STAFF_ROLES),
    "agents:run": {R.ceo, R.admin, R.editor, R.marketing, R.finance},
    "agents:configure": {R.ceo, R.admin},
    "users:manage": {R.ceo, R.admin},
    "audit:read": {R.ceo, R.admin},
    "settings:write": {R.ceo, R.admin},
}


def permissions_for(role: Role) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_token(payload: dict, expires: timedelta) -> str:
    data = dict(payload)
    now = datetime.now(timezone.utc)
    data.update(iat=now, exp=now + expires)
    return jwt.encode(data, get_settings().secret_key, algorithm=ALGO)


def decode_token(token: str, expected_type: str) -> dict:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=[ALGO])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    if data.get("typ") != expected_type:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    return data


def create_access_token(user: User) -> str:
    return create_token(
        {"sub": str(user.id), "typ": "access", "role": user.role.value},
        timedelta(minutes=get_settings().access_token_minutes),
    )


def _token_from_request(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(COOKIE_NAME)


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = _token_from_request(request)
    if not token:
        return None
    try:
        data = decode_token(token, "access")
    except HTTPException:
        return None
    user = db.get(User, int(data["sub"]))
    if not user or not user.is_active:
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    return user


def require(permission: str):
    allowed = PERMISSIONS[permission]

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        return user

    return dependency


def has_permission(user: User, permission: str) -> bool:
    return user.role in PERMISSIONS[permission]


class RateLimiter:
    """In-process sliding-window limiter. For multi-instance deployments swap for Redis
    (see docs/ARCHITECTURE.md, ADR-007)."""

    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, try again later")
        q.append(now)

    def reset(self) -> None:
        self.hits.clear()


login_limiter = RateLimiter(limit=10, window_seconds=300)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
