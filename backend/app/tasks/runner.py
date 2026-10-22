"""后台任务运行器（交换点，文档「四、2」）。

- REDIS_URL 为空（dev 默认）：FastAPI BackgroundTasks 进程内执行；
- REDIS_URL 非空（生产）：请求结束后经 ARQ 投递到 Redis 队列，由 worker
  进程执行（app/tasks/worker.py，重试/延迟由 WorkerSettings 配置）；
- 投递失败（Redis 短暂不可用）自动回退进程内执行，任务不丢。

调用方不变：run_in_background(background_tasks, "task_name", ...)。

任务函数签名约定（ARQ 官方风格）：首参 ctx: dict，由 worker 注入任务上下文，
dev 进程内执行时传 {}。任务模块新增时，web 与 worker 两条路径都要显式导入
（见 app/main.py 与 app/tasks/worker.py）。
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import cast

from fastapi import BackgroundTasks

from app.core.config import settings

logger = logging.getLogger(__name__)

# 任务注册表：任务名 -> 协程函数（dev / ARQ 两种运行形态共用）
TASK_REGISTRY: dict[str, Callable[..., Awaitable[None]]] = {}


def register_task(name: str) -> Callable:
    """装饰器：把协程函数注册进任务表。"""

    def decorator(func: Callable[..., Awaitable[None]]) -> Callable[..., Awaitable[None]]:
        TASK_REGISTRY[name] = func
        return func

    return decorator


def run_in_background(background_tasks: BackgroundTasks, name: str, *args, **kwargs) -> None:
    """按任务名提交后台任务：REDIS_URL 非空走 ARQ 投递，否则进程内执行。"""
    func = TASK_REGISTRY.get(name)
    if func is None:
        logger.error("unknown background task: %s", name)
        return
    if settings.redis_url:
        background_tasks.add_task(_enqueue, name, *args, **kwargs)
    else:
        background_tasks.add_task(_run_swallow, func, *args, **kwargs)


# ARQ 连接池（懒创建，进程级复用）
_arq_pool: object | None = None
_arq_pool_lock = asyncio.Lock()


async def _get_arq_pool() -> object:
    """懒创建 ARQ 连接池（arq.create_pool）。"""
    global _arq_pool
    if _arq_pool is None:
        async with _arq_pool_lock:
            if _arq_pool is None:
                from arq import create_pool
                from arq.connections import RedisSettings

                _arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _arq_pool


async def _enqueue(name: str, *args, **kwargs) -> None:
    """投递任务到 ARQ 队列；失败时回退进程内执行（任务不丢）。"""
    try:
        from arq import ArqRedis

        pool = cast(ArqRedis, await _get_arq_pool())
        await pool.enqueue_job(name, *args, **kwargs)
    except Exception:
        logger.exception("arq enqueue failed, falling back to inline: %s", name)
        func = TASK_REGISTRY.get(name)
        if func is not None:
            await _run_swallow(func, *args, **kwargs)


async def _run_swallow(func: Callable[..., Awaitable[None]], *args, **kwargs) -> None:
    """吞掉后台任务异常只记日志，避免影响主请求响应（ARQ 路径由 worker 重试）。

    任务函数按 ARQ 约定首参为 ctx，进程内执行传 {}（与 worker 注入对齐）。
    """
    try:
        await func({}, *args, **kwargs)
    except Exception:
        logger.exception("background task failed: %s", getattr(func, "__name__", str(func)))
