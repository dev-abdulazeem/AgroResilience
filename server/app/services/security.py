from datetime import datetime, timedelta, timezone

import bcrypt
from jose import JWTError, jwt

from app.config import settings


def _to_bytes(password: str) -> bytes:
    # bcrypt only uses the first 72 bytes of a password
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_to_bytes(password), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_to_bytes(password), hashed.encode("utf-8"))
    except ValueError:
        # malformed hash in the database
        return False


def _create_token(subject: str, expires_minutes: int, token_type: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user_id: str, keep_signed_in: bool = False) -> str:
    minutes = (
        settings.REFRESH_TOKEN_EXPIRE_MINUTES
        if keep_signed_in
        else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return _create_token(user_id, minutes, "access")


def create_refresh_token(user_id: str) -> str:
    return _create_token(user_id, settings.REFRESH_TOKEN_EXPIRE_MINUTES, "refresh")


def decode_token(token: str, expected_type: str = "access") -> str | None:
    """Returns the user id (sub) if valid and of the expected type, else None."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except JWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    return payload.get("sub")