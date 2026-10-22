"""FastAPI 应用入口（里程碑 1–4 装配）。

- CORS：默认放行本地前端 dev server（配置项 cors_origins）；
- Session 中间件：仅供管理后台使用（itsdangerous 签名 cookie，30 分钟）；
- 路由：health / auth（含根路径 verify-email）/ events / admin / dreams / analysis / tags / asr / community / devices；
- lifespan：启动时幂等种子预置标签库（tags 表，44 条 en-US）。
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import Response
from starlette.types import Scope

# 后台任务模块集中导入：@register_task 在导入时执行并填充 TASK_REGISTRY。
# web 进程（本文件）与 ARQ worker 进程（app/tasks/worker.py）是两条独立运行路径，
# 都必须显式导入任务模块——否则 dev 无 Redis（走进程内 BackgroundTasks）时，
# run_in_background 按名查不到任务会静默跳过（表现为不发邮件、不做隐私脱敏）。
# 新增任务模块时，此处与 app/tasks/worker.py 都要补。
import app.services.analysis.service
import app.services.community.moderation
import app.services.email
import app.services.privacy
import app.services.rag
import app.services.retention
import app.services.tagging
from app.admin.router import router as admin_router
from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.routers import (
    account,
    analysis,
    asr,
    auth,
    community,
    devices,
    dreams,
    emotions,
    events,
    health,
    questions,
    safety,
    share,
    stats,
    tags,
)
from app.services.preset_tags import ensure_preset_tags
from app.services.referral_resources import ensure_referral_resources


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """启动时幂等补齐预置标签与危机转介资源（测试 ASGITransport 不触发，需自行种子）。"""
    async with AsyncSessionLocal() as session:
        await ensure_preset_tags(session)
        await ensure_referral_resources(session)
        await session.commit()
    yield


app = FastAPI(title="Dream Diary API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 管理后台会话：与用户 JWT 体系无关，密钥复用配置中的 jwt_secret（dev 便捷，生产可独立配置）
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.jwt_secret,
    max_age=1800,
    same_site="lax",
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(account.router)
app.include_router(auth.public_router)  # /verify-email（根路径，不在 /api/v1 下）
app.include_router(events.router)
app.include_router(admin_router)
app.include_router(dreams.router)
app.include_router(analysis.router)
app.include_router(safety.router)
app.include_router(tags.router)
app.include_router(emotions.router)
app.include_router(questions.router)
app.include_router(asr.router)
app.include_router(community.router)
app.include_router(devices.router)
app.include_router(share.router)
app.include_router(share.public_router)  # /s/{token} 公开落地页（不在 /api/v1 下）
app.include_router(stats.router)

# 分享卡片 PNG（dev 本地目录托管；生产切 S3+CDN 后移除）
Path(settings.share_static_dir).mkdir(parents=True, exist_ok=True)
app.mount(
    "/static/share",
    StaticFiles(directory=settings.share_static_dir),
    name="static",
)

# 命中后端前缀的路径不回退 index.html（保持原生 404，避免 API 404 被前端吞掉）。
# 说明：正常的路由（/api/v1/*、/admin*、/verify-email、/s/{token} 等）先于本挂载匹配；
# 这里主要是兜住这些前缀下的「未定义子路径」，如 /api/v1/unknown 仍返回 JSON 404。
BACKEND_PATH_PREFIXES = frozenset(
    {"/api", "/static", "/s", "/admin", "/verify-email", "/docs", "/redoc", "/openapi.json"}
)


class SPAStaticFiles(StaticFiles):
    """静态文件托管 + SPA 深链接回退（后端兜底）。

    Starlette 的 ``StaticFiles(html=True)`` 只做目录级 ``index.html`` 重定向，
    没有 Nginx ``try_files`` 语义：直接访问或刷新 ``/dreams``、``/login`` 这类
    前端路由会 404（前端用 BrowserRouter，服务端无从预知前端路由）。

    覆写 ``get_response``：文件未命中且路径不属于后端前缀时，回退到 ``index.html``
    交给前端路由处理；后端前缀下的未命中仍抛 404，避免把 API 的 404 伪装成 200。
    """

    def __init__(
        self,
        *,
        directory: str | Path,
        backend_prefixes: frozenset[str],
        html: bool = False,
    ) -> None:
        super().__init__(directory=directory, html=html)
        self._backend_prefixes = backend_prefixes

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # 仅对 GET/HEAD 的 404 做回退（405/401 等原样透出）
            if exc.status_code != 404 or self._is_backend_path(scope["path"]):
                raise
            return await super().get_response("index.html", scope)

    def _is_backend_path(self, request_path: str) -> bool:
        head = "/" + request_path.lstrip("/").split("/", 1)[0]
        return head in self._backend_prefixes


# 前端 SPA（dist 构建产物，根路径托管；须在所有路由之后挂载，避免覆盖 API）
frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.exists():
    app.mount(
        "/",
        SPAStaticFiles(directory=frontend_dist, html=True, backend_prefixes=BACKEND_PATH_PREFIXES),
        name="frontend",
    )
