"""邮件服务（SMTP，文档「二」验证邮件 / 注册欢迎邮件）。

- SMTP 未配置（smtp_host 为空，dev 默认）：仅写日志（[mock-email]），链路可演示；
- SMTP 已配置：经 smtplib 发送（465+SSL / 587+STARTTLS 由 smtp_use_tls 区分），
  同步库经 asyncio.to_thread 执行避免阻塞事件循环；
- 任务经 tasks/runner.py 注册表按名提交（BackgroundTasks / ARQ 两种形态调用方不变）；
- 发送失败区分处理：永久失败（如 5xx）记日志不抛出，邮件属尽力而为的通知；
  瞬时失败（4xx 响应 / 连接类故障，如「454 too frequently sending」）抛
  TransientEmailError，交由 ARQ 按 max_tries / retry_delay 自动重试，避免
  被限流时静默丢信（dev 无 Redis 时由 runner._run_swallow 兜底）。
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)


class TransientEmailError(Exception):
    """SMTP 瞬时投递失败（4xx 响应 / 连接类故障），抛出以便 ARQ 重试。"""


# 连接层瞬时故障：服务端断开 / 连接失败 / 网络超时（OSError 含 TimeoutError、ConnectionError）
_TRANSIENT_ERRORS: tuple[type[BaseException], ...] = (
    smtplib.SMTPConnectError,
    smtplib.SMTPServerDisconnected,
    OSError,
)


def _is_transient(exc: BaseException) -> bool:
    """判断 SMTP 异常是否可重试：4xx = 临时拒绝；连接类故障亦可重试。"""
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500
    return isinstance(exc, _TRANSIENT_ERRORS)

# 邮件正文统一中英双语（不区分用户语言；邮件内容不承接梦境/解读内容，仅链接与合规话术）
_WELCOME_SUBJECT = "Welcome to Dream Diary / 欢迎加入梦境日记"
_WELCOME_BODY = (
    "Welcome to Dream Diary!\n\n"
    "Your private space for recording and understanding dreams is ready.\n"
    "A few things we promise:\n"
    "- Your dreams stay private by default; nothing is shared unless you choose to.\n"
    "- Personal details are automatically redacted before anything becomes visible "
    "to others.\n"
    "- Interpretations are hypothetical reflections, never predictions.\n\n"
    f"Start writing: {settings.app_base_url}/record\n\n"
    "----------------------------------------\n\n"
    "欢迎加入梦境日记！\n\n"
    "你的私人空间已准备好，可以开始记录并理解自己的梦了。\n"
    "我们的几点承诺：\n"
    "- 梦境默认完全私密，除非你主动选择，否则不会被分享。\n"
    "- 任何内容对他人可见之前，个人隐私信息都会被自动脱敏。\n"
    "- 解读只是假想式的映照，绝非预言。\n\n"
    f"开始记录：{settings.app_base_url}/record\n\n"
    "— The Dream Diary team / 梦境日记团队"
)

_VERIFICATION_SUBJECT = "Confirm your email - Dream Diary / 请验证你的邮箱 - 梦境日记"

_ACCOUNT_DELETED_SUBJECT = "Your account has been deleted - Dream Diary / 你的账户已注销 - 梦境日记"
_ACCOUNT_DELETED_BODY = (
    "Your Dream Diary account has been deleted.\n\n"
    "What happens now:\n"
    "- You can no longer sign in, and your dreams are no longer visible in the community.\n"
    "- Any share links you created have stopped working immediately.\n"
    "- Your data is kept for a 30-day grace period, during which it can be restored. "
    "After that it is permanently removed.\n\n"
    "If you did not request this, please contact us as soon as possible.\n\n"
    "----------------------------------------\n\n"
    "你的梦境日记账户已注销。\n\n"
    "接下来的变化：\n"
    "- 你将无法再登录，你的梦境也不会再出现在社区中。\n"
    "- 你曾经创建的分享链接会立即失效。\n"
    "- 你的数据会保留 30 天冷静期，期间可以恢复；超过后将永久删除。\n\n"
    "如果这不是你本人的操作，请尽快联系我们。\n\n"
    "— The Dream Diary team / 梦境日记团队"
)


def _build_message(to_email: str, subject: str, body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)
    return message


async def _deliver(to_email: str, subject: str, body: str) -> None:
    """发送邮件：SMTP 未配置走日志 Mock；已配置经 to_thread 发送。"""
    if not settings.smtp_host:
        logger.info(
            "[mock-email] would send to=%s subject=%r (SMTP not configured)", to_email, subject
        )
        return
    message = _build_message(to_email, subject, body)

    def _send() -> None:
        if settings.smtp_use_tls:
            client = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=15.0
            )
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15.0)
            client.starttls()
        try:
            if settings.smtp_username:
                client.login(settings.smtp_username, settings.smtp_password)
            client.send_message(message)
        finally:
            # 发送失败后服务端常已断开连接，quit() 会再抛异常掩盖原始错误，故吞掉
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                pass

    try:
        await asyncio.to_thread(_send)
    except Exception as exc:
        # 瞬时失败（4xx / 连接类）转成可重试异常向上抛；其余保持原样
        if _is_transient(exc):
            raise TransientEmailError(str(exc)) from exc
        raise


@register_task("send_verification_email")
async def send_verification_email(ctx: dict, to_email: str, token: str) -> None:
    """发送邮箱验证邮件（中英双语）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    """
    link = f"{settings.app_base_url}/verify-email?token={token}"
    body = (
        "Welcome to Dream Diary!\n\n"
        "Please confirm your email address to activate your account:\n"
        f"{link}\n\n"
        "If you did not create this account, you can safely ignore this email.\n\n"
        "----------------------------------------\n\n"
        "欢迎加入梦境日记！\n\n"
        "请点击下方链接确认你的邮箱地址，以激活账户：\n"
        f"{link}\n\n"
        "如果这不是你本人注册的账户，忽略本邮件即可。\n\n"
        "— The Dream Diary team / 梦境日记团队"
    )
    try:
        await _deliver(to_email, _VERIFICATION_SUBJECT, body)
        logger.info("verification email sent: to=%s", to_email)
    except TransientEmailError:
        logger.warning("verification email transient failure, will retry: to=%s", to_email)
        raise
    except Exception:
        logger.exception("verification email delivery failed: to=%s", to_email)


@register_task("send_welcome_email")
async def send_welcome_email(ctx: dict, to_email: str) -> None:
    """发送注册欢迎邮件（新用户注册成功后触发；welcome_email_enabled 控制）。"""
    if not settings.welcome_email_enabled:
        return
    try:
        await _deliver(to_email, _WELCOME_SUBJECT, _WELCOME_BODY)
        logger.info("welcome email sent: to=%s", to_email)
    except TransientEmailError:
        logger.warning("welcome email transient failure, will retry: to=%s", to_email)
        raise
    except Exception:
        logger.exception("welcome email delivery failed: to=%s", to_email)


@register_task("send_account_deleted_email")
async def send_account_deleted_email(ctx: dict, to_email: str) -> None:
    """发送账号注销确认邮件（中英双语；账户注销成功后触发）。"""
    try:
        await _deliver(to_email, _ACCOUNT_DELETED_SUBJECT, _ACCOUNT_DELETED_BODY)
        logger.info("account deleted email sent: to=%s", to_email)
    except TransientEmailError:
        logger.warning("account deleted email transient failure, will retry: to=%s", to_email)
        raise
    except Exception:
        logger.exception("account deleted email delivery failed: to=%s", to_email)
