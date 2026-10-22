"""pytest 公共夹具：内存 SQLite + 依赖覆盖 + HTTP 客户端。

- 每个测试函数独享一套内存库（StaticPool 保证同一 engine 内连接共享同一库）；
- 通过 app.dependency_overrides 替换 get_db，使请求级会话指向测试库；
- autouse 夹具固定 email_auto_verify=True（与 .env 无关，测试确定性）；
  需要 pending_verification 场景的测试自行用 monkeypatch 覆盖为 False；
- autouse 夹具强制 LLM / ASR 走 mock 并清空密钥：.env 可能配了真实 provider，
  否则后台解读任务会真连网络 API（单条用例可达数十秒）、ASR 默认 provider 用例
  会因真实引擎不支持 webm 而失败。需要真实 provider 行为（如 openai_compatible）
  的用例自行 monkeypatch 覆盖。
"""

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.llm.provider import set_provider


@pytest.fixture(autouse=True)
def _force_dev_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """测试统一走确定性 dev 行为；verify-email 用例自行覆盖。"""
    monkeypatch.setattr(settings, "email_auto_verify", True)
    # 强制 LLM 走 mock：避免 .env 的真实 provider 令测试真连网络（慢且烧额度）
    monkeypatch.setattr(settings, "llm_provider", "mock")
    monkeypatch.setattr(settings, "llm_api_key", "")
    # 强制 ASR 走 mock 并清空密钥：同理 .env 可能配了 volcengine 真实 provider，
    # 否则默认 provider 的用例（如 test_transcribe_success）会真连网络并因
    # webm 不受支持而 502。需要真实 provider 行为的用例自行 monkeypatch 覆盖。
    monkeypatch.setattr(settings, "asr_provider", "mock")
    monkeypatch.setattr(settings, "asr_api_key", "")
    monkeypatch.setattr(settings, "asr_volc_api_key", "")
    set_provider(None)  # 清掉可能由 .env 构建的真实 provider 单例
    yield
    set_provider(None)  # 防止 mock 单例泄漏到下一个用例


@pytest.fixture
async def test_engine() -> AsyncIterator[Any]:
    """内存 SQLite 引擎：建全部表后交付，测试结束销毁。"""
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(test_engine: Any) -> async_sessionmaker[AsyncSession]:
    """测试库会话工厂（供用例直接改库，如 banned 用户场景）。"""
    return async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture
async def client(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncClient]:
    """ASGI 测试客户端：请求会话指向测试内存库。"""

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def current_year() -> int:
    return datetime.now(UTC).year


@pytest.fixture
def register_payload(current_year: int) -> dict[str, Any]:
    """合法注册载荷（默认成年 + 三同意项全接受）。"""
    return {
        "email": "user@example.com",
        "password": "sup3rs3cret!",
        "birth_year": current_year - 30,
        "country": "US",
        "timezone": "America/New_York",
        "consents": {
            "terms_of_service": True,
            "privacy_policy": True,
            "age_declaration": True,
        },
    }


async def register_user(
    client: AsyncClient, payload: dict[str, Any]
) -> dict[str, Any]:
    """注册一个用户并返回 201 JSON（含 access_token / refresh_token）。"""
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
async def auth_headers(
    client: AsyncClient, register_payload: dict[str, Any]
) -> dict[str, str]:
    """注册用户并返回 Bearer 请求头（梦境/ASR 等需登录接口共用）。"""
    user = await register_user(client, register_payload)
    return {"Authorization": f"Bearer {user['access_token']}"}


async def login(client: AsyncClient, email: str, password: str) -> dict[str, Any]:
    """OAuth2 密码表单登录，返回 token 对 JSON。"""
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def anon_id() -> str:
    """匿名上报用的 UUID 字符串。"""
    return str(uuid.uuid4())
