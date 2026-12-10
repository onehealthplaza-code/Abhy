"""Authentication (bcrypt + signed JWT in an httpOnly cookie or Bearer header) and
role-based access control. The permission matrix is the single source of truth for RBAC."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
import pyotp
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import STAFF_ROLES, Role, User

log = logging.getLogger("nexora.security")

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


def token_still_valid(user: User, data: dict) -> bool:
    """Tokens issued before a password reset/change or MFA change are revoked."""
    if user.tokens_valid_after is None:
        return True
    return int(data.get("iat", 0)) >= int(user.tokens_valid_after.timestamp())


# ---------------------------------------------------------------- two-factor authentication (TOTP, RFC 6238)
def _fernet() -> Fernet:
    key = hashlib.sha256((get_settings().secret_key + ":mfa").encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def new_totp_secret() -> str:
    return pyotp.random_base32()


def _now() -> datetime:  # replaced by the test suite's clock
    return datetime.now(timezone.utc)


def totp_step(secret: str, code: str) -> int | None:
    """The 30-second time step the code belongs to (now, or one step either side), or None if it doesn't match."""
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret)
    current = totp.timecode(_now())
    for step in (current, current - 1, current + 1):
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


def verify_totp(secret: str, code: str) -> bool:
    return totp_step(secret, code) is not None


def totp_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="NEXORA AI")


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
    if not user or not user.is_active or not token_still_valid(user, data):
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
        if get_settings().require_staff_mfa and user.role in STAFF_ROLES and not user.mfa_enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Two-factor authentication must be set up before using the Command Center")
        return user

    return dependency


def has_permission(user: User, permission: str) -> bool:
    return user.role in PERMISSIONS[permission]


_redis_client = None


def get_redis():
    """Shared Redis client when REDIS_URL is set; None otherwise."""
    global _redis_client
    url = get_settings().redis_url
    if not url:
        return None
    if _redis_client is None:
        import redis

        _redis_client = redis.Redis.from_url(url, socket_timeout=2)
    return _redis_client


class RateLimiter:
    """Fixed-window limiter shared across API instances through Redis (REDIS_URL).
    Falls back to an in-process sliding window when Redis is not configured (single instance only)."""

    instances: list["RateLimiter"] = []

    def __init__(self, limit: int, window_seconds: int, name: str = "rl"):
        RateLimiter.instances.append(self)
        self.limit = limit
        self.window = window_seconds
        self.name = name
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        r = get_redis()
        if r is not None:
            bucket = f"nexora:{self.name}:{key}:{int(time.time() // self.window)}"
            try:
                pipe = r.pipeline()
                pipe.incr(bucket)
                pipe.expire(bucket, self.window + 1)
                count = pipe.execute()[0]
            except Exception:  # Redis outage: fail open but log, so logins keep working
                log.exception("Rate limiter unavailable")
                return
            if count > self.limit:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, try again later")
            return
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, try again later")
        q.append(now)

    def reset(self) -> None:
        self.hits.clear()
        r = get_redis()
        if r is not None:
            for k in r.scan_iter(f"nexora:{self.name}:*"):
                r.delete(k)


def reset_all_limiters() -> None:
    for lim in RateLimiter.instances:
        lim.reset()


login_limiter = RateLimiter(limit=10, window_seconds=300, name="login")
reset_limiter = RateLimiter(limit=5, window_seconds=900, name="pwreset")
mfa_limiter = RateLimiter(limit=8, window_seconds=300, name="mfa")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
