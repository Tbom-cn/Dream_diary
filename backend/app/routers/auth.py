"""认证与年龄门槛路由（里程碑 3）。

- 注册：三同意项强制全接受 + 满 18 岁年龄门槛（合规证据落 consents / age_gates）；
- 登录：OAuth2 密码表单（pending / banned 拒绝）；
- 刷新：refresh token 轮换（旧会话立即撤销，服务端只存 sha256 哈希）；
- 登出：撤销 refresh 会话，幂等返回 204；
- 邮箱验证落地页挂在根路径 /verify-email（邮件链接直接可达，不在 /api/v1 下）。
"""

import random
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.events import record_event
from app.core.language import normalize_language
from app.core.security import (
    create_access_token,
    create_email_verification_token,
    create_refresh_token,
    decode_token,
    hash_password,
    sha256_hex,
    verify_password,
)
from app.db.base import utc_now
from app.db.session import get_db
from app.models import AgeGate, AuthSession, Consent, ConsentType, User, UserStatus
from app.schemas.auth import MeOut, RefreshIn, RegisterIn, RegisterOut, TokenPairOut
from app.tasks.runner import run_in_background

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
# 邮箱验证落地页：挂根路径
public_router = APIRouter(tags=["auth"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

# 防时序攻击哑哈希：邮箱不存在时也执行一次 argon2 校验，避免响应时间泄露注册状态
_DUMMY_HASH = hash_password("dummy-password-for-timing-guard")

# 验证结果 HTML 页面（中英双语，简单内联样式，MVP 无独立前端页面）
# 两者均为流程页，不承载可收录内容：head 内统一声明 noindex
_VERIFY_OK_HTML = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="robots" content="noindex">'
    "<title>Email Verified / 邮箱已验证</title></head>"
    '<body style="font-family:sans-serif;text-align:center;padding-top:4rem;">'
    "<h1>Email verified / 邮箱已验证</h1>"
    "<p>Your account is now active. You can close this page and log in.<br>"
    "你的账户已激活，可以关闭本页并登录了。</p></body></html>"
)
_VERIFY_FAIL_HTML = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="robots" content="noindex">'
    "<title>Verification Failed / 验证失败</title></head>"
    '<body style="font-family:sans-serif;text-align:center;padding-top:4rem;">'
    "<h1>Verification failed / 验证失败</h1><p>{message}</p></body></html>"
)


def _generate_display_name() -> str:
    """为新用户生成随机展示名：Dreamer_<4 位随机数>。"""
    suffix = random.randint(1000, 9999)
    return f"Dreamer_{suffix}"


async def get_current_user(
    token: str = Depends(oauth2_scheme), db: AsyncSession = Depends(get_db)
) -> User:
    """解析 Bearer access token 并加载当前用户；无效 / 过期 / 非 active 一律 401。"""
    credentials_error = HTTPException(
        status_code=401,
        detail="invalid_or_expired_token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = decode_token(token, "access")
        user_id = uuid.UUID(claims.get("sub", ""))
    except Exception:
        raise credentials_error
    user = await db.get(User, user_id)
    # 已注销（deleted_at 置位）用户：所有 token 立即失效
    if user is None or user.deleted_at is not None or user.status is not UserStatus.active:
        raise credentials_error
    return user


@router.post("/register", response_model=RegisterOut, status_code=201)
async def register(
    payload: RegisterIn,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> RegisterOut:
    """注册：年龄门槛 + 同意项 + 邮箱唯一性，成功写合规证据与埋点事件。"""
    # 1) 三同意项必须全部接受
    if not (
        payload.consents.terms_of_service
        and payload.consents.privacy_policy
        and payload.consents.age_declaration
    ):
        raise HTTPException(status_code=422, detail="consents_required")

    # 2) 年龄门槛：按当前年份计算周岁，未满 18（含未来年份）拒绝
    current_year = utc_now().year
    if current_year - payload.birth_year < 18:
        raise HTTPException(status_code=422, detail="age_gate_failed")

    # 3) 时区必须是合法 IANA 名称（如 Asia/Shanghai）
    try:
        ZoneInfo(payload.timezone)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        raise HTTPException(status_code=422, detail="invalid_timezone")

    # 4) 邮箱唯一性（统一小写存储）
    email = payload.email.lower()
    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=409, detail="email_already_registered")

    # 5) 建用户：dev 默认 auto-verify 直接激活；否则 pending 等待邮箱验证
    initial_status = (
        UserStatus.active if settings.email_auto_verify else UserStatus.pending_verification
    )
    country = payload.country.upper()
    # 内容语言：body.language → Accept-Language 首选子标签 → DEFAULT_LANGUAGE，
    # 统一归一化后落库（避免 zh / zh-Hans-CN 等变体写进库）
    accept = request.headers.get("accept-language", "")
    accept_first = accept.split(",")[0].split(";")[0].strip() if accept else None
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        status=initial_status,
        birth_year=payload.birth_year,
        country=country,
        timezone=payload.timezone,
        language=normalize_language(payload.language or accept_first),
        display_name=_generate_display_name(),
    )
    db.add(user)
    await db.flush()  # 先拿 user.id 供关联记录使用

    # 6) 合规证据链：三条同意记录 + 年龄门槛通过记录
    for consent_type in ConsentType:
        db.add(
            Consent(user_id=user.id, consent_type=consent_type, accepted=True, accepted_at=utc_now())
        )
    db.add(
        AgeGate(user_id=user.id, birth_year=payload.birth_year, country=country, passed_at=utc_now())
    )

    # 7) 服务端权威埋点：年龄门槛通过 + 注册完成
    await record_event(
        db,
        "age_gate_pass",
        user_id=user.id,
        props={"birth_year": payload.birth_year, "country": country},
    )
    await record_event(
        db,
        "signup_complete",
        user_id=user.id,
        props={"source": "email", "referrer_share_token": payload.referrer_share_token},
    )

    # 8) auto-verify：直接签发 token 对并落会话，注册即完成，发欢迎邮件；
    #    否则仅发验证邮件，欢迎邮件待邮箱验证通过后（verify_email）再发。
    access_token: str | None = None
    refresh_token: str | None = None
    if initial_status is UserStatus.active:
        access_token = create_access_token(user.id)
        refresh_token = create_refresh_token(user.id)
        db.add(
            AuthSession(
                user_id=user.id,
                refresh_token_hash=sha256_hex(refresh_token),
                expires_at=utc_now() + timedelta(days=settings.refresh_token_expire_days),
            )
        )
        # auto-verify 注册即完成，此处发欢迎邮件（任务内部由 welcome_email_enabled 控制，
        # SMTP 未配置时走日志 Mock，发送失败仅记日志不影响注册主流程）
        run_in_background(background_tasks, "send_welcome_email", to_email=email)
    else:
        # pending 分支只发验证邮件，避免注册瞬间对同一收件人连发两封触发 SMTP 反垃圾限流
        verification_token = create_email_verification_token(user.id)
        run_in_background(
            background_tasks, "send_verification_email", to_email=email, token=verification_token
        )

    await db.commit()
    return RegisterOut(
        id=user.id,
        email=user.email,
        status=user.status,
        birth_year=user.birth_year,
        country=user.country,
        timezone=user.timezone,
        language=user.language,
        created_at=user.created_at,
        display_name=user.display_name,
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer" if access_token else None,
    )


@router.post("/login", response_model=TokenPairOut)
async def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
) -> TokenPairOut:
    """登录（OAuth2 密码表单）：pending → 403、banned → 403、凭证错误 → 401。"""
    email = form.username.lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None or user.deleted_at is not None:
        # 邮箱不存在（或已注销）也执行一次哈希校验，统一响应时间
        verify_password(form.password, _DUMMY_HASH)
        raise HTTPException(status_code=401, detail="invalid_credentials")
    if not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid_credentials")
    if user.status is UserStatus.pending_verification:
        raise HTTPException(status_code=403, detail="email_not_verified")
    if user.status is UserStatus.banned:
        raise HTTPException(status_code=403, detail="account_banned")

    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token(user.id)
    user_agent = request.headers.get("user-agent")
    db.add(
        AuthSession(
            user_id=user.id,
            refresh_token_hash=sha256_hex(refresh_token),
            expires_at=utc_now() + timedelta(days=settings.refresh_token_expire_days),
            user_agent=user_agent[:512] if user_agent else None,
            ip=request.client.host if request.client else None,
        )
    )
    await db.commit()
    return TokenPairOut(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenPairOut)
async def refresh_tokens(payload: RefreshIn, db: AsyncSession = Depends(get_db)) -> TokenPairOut:
    """刷新 token：校验 refresh 会话有效性 → 轮换（撤销旧会话 + 签发新 token 对）。"""
    invalid = HTTPException(status_code=401, detail="invalid_refresh_token")
    try:
        claims = decode_token(payload.refresh_token, "refresh")
        user_id = uuid.UUID(claims.get("sub", ""))
    except Exception:
        raise invalid

    session_row = await db.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == sha256_hex(payload.refresh_token))
    )
    if session_row is None or not session_row.is_valid:
        raise HTTPException(status_code=401, detail="refresh_token_expired_or_revoked")

    user = await db.get(User, user_id)
    if user is None or user.status is not UserStatus.active:
        raise invalid

    # 轮换：旧会话立即撤销（reuse 防御），新 refresh 落新会话
    session_row.revoked_at = utc_now()
    new_refresh = create_refresh_token(user.id)
    db.add(
        AuthSession(
            user_id=user.id,
            refresh_token_hash=sha256_hex(new_refresh),
            expires_at=utc_now() + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await db.commit()
    return TokenPairOut(access_token=create_access_token(user.id), refresh_token=new_refresh)


@router.post("/logout", status_code=204)
async def logout(payload: RefreshIn, db: AsyncSession = Depends(get_db)) -> None:
    """登出：撤销 refresh token 对应会话；token 无效也返回 204（幂等）。"""
    session_row = await db.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == sha256_hex(payload.refresh_token))
    )
    if session_row is not None and session_row.revoked_at is None:
        session_row.revoked_at = utc_now()
        await db.commit()


@router.get("/me", response_model=MeOut)
async def me(current_user: User = Depends(get_current_user)) -> User:
    """当前登录用户信息。"""
    return current_user


@public_router.get("/verify-email")
async def verify_email(
    token: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)
):
    """邮箱验证落地页：成功 200 HTML；无效链接 / 已验证 / 用户不存在 400 HTML。"""

    def fail(message: str) -> HTMLResponse:
        return HTMLResponse(_VERIFY_FAIL_HTML.format(message=message), status_code=400)

    try:
        claims = decode_token(token, "email_verification")
        user_id = uuid.UUID(claims.get("sub", ""))
    except Exception:
        return fail("Invalid or expired verification link.<br>验证链接无效或已过期。")

    user = await db.get(User, user_id)
    if user is None:
        return fail("Invalid or expired verification link.<br>验证链接无效或已过期。")
    if user.status is UserStatus.active:
        # auto-verify 模式或已验证：链接视为已使用
        return fail("This verification link has already been used.<br>该验证链接已被使用。")

    user.status = UserStatus.active
    await db.commit()
    # 验证通过，注册流程完成，此处补发欢迎邮件（任务内部由 welcome_email_enabled 控制，
    # SMTP 未配置时走日志 Mock，发送失败仅记日志不影响验证结果）
    run_in_background(background_tasks, "send_welcome_email", to_email=user.email)
    return HTMLResponse(_VERIFY_OK_HTML)
