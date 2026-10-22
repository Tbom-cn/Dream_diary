"""认证安全工具：argon2 密码哈希 + HS256 JWT + refresh token 哈希。

- access token 15 分钟、refresh token 30 天（文档「四、2」）。
- refresh token 明文绝不落库，只存 sha256 哈希到 auth_sessions.refresh_token_hash。
- 邮箱验证 token 为自包含短期 JWT（MVP 简化，不建独立表；
  auto-verify 模式下用户已 active，验证端点对已 active 用户返回 400，等价于「token 已标记使用」）。
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings

_pwd_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """argon2 哈希用户密码。"""
    return _pwd_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """校验密码；不匹配或哈希格式非法一律返回 False。"""
    try:
        return _pwd_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def _create_token(subject: str, token_type: str, expires_delta: timedelta) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: uuid.UUID) -> str:
    return _create_token(str(user_id), "access", timedelta(minutes=settings.access_token_expire_minutes))


def create_refresh_token(user_id: uuid.UUID) -> str:
    return _create_token(str(user_id), "refresh", timedelta(days=settings.refresh_token_expire_days))


def create_email_verification_token(user_id: uuid.UUID) -> str:
    return _create_token(
        str(user_id), "email_verification", timedelta(hours=settings.email_verification_token_expire_hours)
    )


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    """解码并校验 JWT（含过期校验）；类型不符或无效抛 jwt.PyJWTError / ValueError。"""
    claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if claims.get("type") != expected_type:
        raise ValueError("token type mismatch")
    return claims


def sha256_hex(value: str) -> str:
    """refresh token 仅存 sha256 哈希（文档「三、1」auth_sessions）。"""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
