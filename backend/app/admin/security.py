"""管理后台安全工具（文档「十、1」鉴权要求，里程碑 9）。

- 登录限流：同一来源 IP 失败 5 次锁定 15 分钟（进程内存计数，单实例部署）；
- IP 白名单：settings.admin_allowed_ips 非空时仅放行名单内来源；
- 审计助手：write_audit 统一写 admin_audit_logs（仅追加）。
"""

import ipaddress
import time
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import AdminAuditLog

# 登录限流参数（文档「十、1」：失败 5 次锁定 15 分钟）
_FAIL_LIMIT = 5
_LOCK_SECONDS = 15 * 60

# 进程内存计数：ip -> [失败次数, 锁定截止时间戳（0 = 未锁定）]
_login_failures: dict[str, list[int | float]] = {}


def client_ip(request: Request) -> str:
    """取来源 IP（反代后由部署层设置 X-Forwarded-For 时以直连地址为准，MVP 取 client.host）。"""
    return request.client.host if request.client else "unknown"


def is_ip_allowed(request: Request) -> bool:
    """IP 白名单校验：空名单放行一切；非空时精确匹配（支持 CIDR 写法）。"""
    if not settings.admin_allowed_ips:
        return True
    ip = client_ip(request)
    for entry in settings.admin_allowed_ips:
        try:
            if ipaddress.ip_address(ip) in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            if ip == entry:
                return True
    return False


def login_locked_remaining_seconds(ip: str) -> int:
    """该 IP 剩余锁定秒数（0 = 未锁定）。"""
    entry = _login_failures.get(ip)
    if not entry:
        return 0
    remaining = int(entry[1] - time.monotonic())
    return max(0, remaining)


def register_login_failure(ip: str) -> None:
    """记录一次登录失败；达到阈值即锁定 15 分钟。"""
    entry = _login_failures.setdefault(ip, [0, 0.0])
    entry[0] = int(entry[0]) + 1
    if entry[0] >= _FAIL_LIMIT:
        entry[1] = time.monotonic() + _LOCK_SECONDS


def register_login_success(ip: str) -> None:
    """登录成功清零计数。"""
    _login_failures.pop(ip, None)


def reset_login_limiter() -> None:
    """清空限流状态（测试用）。"""
    _login_failures.clear()


# 路由层当前使用的审计 action 清单（write_audit 的 action 取值约定，仅追加不枚举校验）：
#   login_success / login_failed            —— 登录
#   ban_user / unban_user                   —— 用户封禁与解封
#   delete_user                             —— 用户物理删除（连同全部个人数据）
#   hide_dream / unhide_dream               —— 梦境下架与恢复
#   hide_comment / unhide_comment           —— 评论隐藏与恢复
#   report_action / report_dismiss / report_rereview —— 举报采纳处置 / 驳回 / 一键复审
#   mark_referral_shown                     —— 安全事件补标"已展示转介资源"（数据修复）
#   knowledge_create / knowledge_update_status / knowledge_delete —— 知识库条目维护
#   referral_create / referral_update / referral_delete —— 转介资源维护
#   ai_config_update                        —— AI 配置页保存（AI 网关/ASR/RAG/功能开关）
#   alert_test                              —— 红线告警 Webhook 测试
async def write_audit(
    db: AsyncSession,
    *,
    action: str,
    target_type: str,
    target_id: str | None = None,
    detail: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """写一条管理审计日志（仅追加；不 commit，沿用调用方事务）。"""
    payload: dict[str, Any] = dict(detail or {})
    if ip:
        payload["ip"] = ip
    db.add(
        AdminAuditLog(
            admin_user="admin",
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=payload,
        )
    )
    await db.flush()
