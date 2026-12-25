"""Login with JSON Web Tokens (JWT), plus simple rate limits.

Same idea as ASP.NET Core's JWT bearer auth: log in once, get a signed token,
and send it as "Authorization: Bearer <token>" on every request.
"""
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from threading import Lock

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select

from app.config import get_settings
from app.store import User, session

passwords = PasswordHash.recommended()  # Argon2, a slow hash made for passwords
bearer = HTTPBearer(auto_error=False)


@lru_cache
def jwt_secret() -> str:
    return get_settings().jwt_secret or secrets.token_urlsafe(48)


def create_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=get_settings().token_minutes)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": expires}, jwt_secret(), algorithm="HS256")


def authenticate(username: str, password: str) -> User | None:
    with session() as db:
        user = db.scalar(select(User).where(User.username == username))
    if user is None:
        passwords.hash(password)  # same work either way, so timing doesn't reveal usernames
        return None
    return user if passwords.verify(password, user.password_hash) else None


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in", headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise unauthorized
    with session() as db:
        user = db.get(User, int(payload["sub"]))
    if user is None:
        raise unauthorized
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
    return user


class RateLimiter:
    """Allows `limit` events per key in any 60-second window (a sliding window)."""

    def __init__(self, limit_fn, window: float = 60.0):
        self.limit_fn = limit_fn
        self.window = window
        self.events: dict[str, deque] = defaultdict(deque)
        self.lock = Lock()

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self.lock:
            q = self.events[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit_fn():
                retry = int(self.window - (now - q[0])) + 1
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                    f"Too many requests. Try again in {retry} seconds.",
                                    headers={"Retry-After": str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self.lock:
            self.events.clear()


question_limiter = RateLimiter(lambda: get_settings().questions_per_minute)
login_limiter = RateLimiter(lambda: get_settings().logins_per_minute)


def ensure_demo_users() -> None:
    """Create (or update) the two demo users from the passwords in the settings."""
    s = get_settings()
    with session() as db:
        for username, password, role in [("demo", s.demo_password, "user"), ("admin", s.admin_password, "admin")]:
            user = db.scalar(select(User).where(User.username == username))
            if user is None:
                db.add(User(username=username, password_hash=passwords.hash(password), role=role))
            elif not passwords.verify(password, user.password_hash):
                user.password_hash = passwords.hash(password)
        db.commit()
