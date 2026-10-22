"""ARQ worker 入口（生产形态，文档「四、2」）。

启动（REDIS_URL 非空时）：cd backend && arq app.tasks.worker.WorkerSettings
（deploy/docker-compose.yml 的 worker 服务同镜像，command 覆盖为该命令）。

重试模型：任务函数内部已处理完的业务失败（如 interpret_dream 置 failed）
正常返回不重试；瞬时异常（DB/网络抖动）向上抛出 → ARQ 按 max_tries /
retry_delay 自动重试。dev 无 Redis 时不启动 worker，任务走 BackgroundTasks。
"""

import logging
from datetime import timedelta
from typing import ClassVar

from arq import cron
from arq.connections import RedisSettings

# 导入全部任务模块：确保 @register_task 装饰器执行、TASK_REGISTRY 填充
import app.services.analysis.service
import app.services.community.moderation
import app.services.email
import app.services.privacy
import app.services.rag
import app.services.retention
import app.services.tagging  # noqa: F401
from app.core.config import settings
from app.services.retention import purge_expired_deleted_accounts
from app.tasks.runner import TASK_REGISTRY

logger = logging.getLogger(__name__)


async def on_startup(ctx: dict) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info("arq worker started with %d tasks", len(TASK_REGISTRY))


class WorkerSettings:
    """ARQ WorkerSettings：从注册表批量注册任务，重试参数来自环境配置。"""

    functions: ClassVar[list] = list(TASK_REGISTRY.values())
    # REDIS_URL 为空时退回本机默认，仅保证模块可导入；实际 worker 部署必须配置
    redis_settings = (
        RedisSettings.from_dsn(settings.redis_url)
        if settings.redis_url
        else RedisSettings(host="localhost")
    )
    # ARQ 的 max_tries 是总尝试次数（含首次）：配置 3 次重试 → 4 次尝试
    max_tries = settings.task_max_retries + 1
    retry_delay = timedelta(seconds=settings.task_retry_delay_seconds)
    max_jobs = 4
    # 单任务最长执行时间。解读任务最坏链路：安全分类全超时 4×llm_timeout_seconds
    # （降级 L1 后继续）+ 解读生成最多 2 轮（language 校验失败重生成 1 次）×
    # 每轮 4 次尝试 × llm_timeout_interpretation_seconds；按默认生产配置
    # （60s + 2×4×120s）= 1200s，留余量取 1500s。调大 LLM 超时需同步复查本值。
    job_timeout = timedelta(seconds=1500)
    keep_result = 3600
    on_startup = on_startup
    # 定时任务：每日 03:00（UTC）物理清除冷静期已过期的注销账号
    cron_jobs: ClassVar[list] = [cron(purge_expired_deleted_accounts, hour=3, minute=0)]
