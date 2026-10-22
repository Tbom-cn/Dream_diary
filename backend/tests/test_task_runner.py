"""任务运行器与隐私兜底任务测试（A3：ARQ 交换点 + sanitize_dream）。"""

import ast
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import register_user
from fastapi import BackgroundTasks
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db.base import utc_now
from app.models import Dream, Emotion, EventLog, LlmCall, ShareCard, User, UserStatus
from app.services.retention import purge_expired_accounts
from app.services.safety.pii import redact_pii
from app.tasks import runner
from app.tasks.worker import WorkerSettings


async def _drain(bg: BackgroundTasks) -> None:
    """手动执行 BackgroundTasks 登记的任务（Starlette BackgroundTask.__call__）。"""
    for task in bg.tasks:
        await task()


async def make_user(
    session_factory: async_sessionmaker[AsyncSession], email: str
) -> User:
    async with session_factory() as session:
        user = User(
            email=email,
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$fakefakesalt$fakefakefake",
            status=UserStatus.active,
            birth_year=1990,
            country="US",
            timezone="America/New_York",
        )
        session.add(user)
        await session.commit()
        return user


async def make_dream(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    *,
    title: str | None = None,
    summary: str,
) -> Dream:
    async with session_factory() as session:
        dream = Dream(
            user_id=user_id,
            title=title,
            content="I was flying over the ocean.",
            summary_blurred=summary,
            emotion_primary=Emotion.calm,
            emotion_intensity=2,
            occurred_at=utc_now(),
        )
        session.add(dream)
        await session.commit()
        return dream


# ---------------------------------------------------------------------------
# redact_pii / build_summary：摘要暴露面同步掩码（第一道）
# ---------------------------------------------------------------------------


def test_redact_pii_masks_contact_info() -> None:
    text = "Email me at john.doe@example.com or call 212-555-0143 about 42 Elm Street."
    redacted, changed = redact_pii(text)
    assert changed
    assert "john.doe@example.com" not in redacted
    assert "212-555-0143" not in redacted
    assert "42 Elm Street" not in redacted
    assert "[removed]" in redacted


def test_redact_pii_no_hit_unchanged() -> None:
    text = "I was flying over the ocean with no land in sight."
    redacted, changed = redact_pii(text)
    assert not changed
    assert redacted == text


def test_build_summary_masks_pii() -> None:
    from app.schemas.dream import build_summary

    summary = build_summary("I met john.doe@example.com in the dream.", ["ocean"])
    assert "john.doe@example.com" not in summary


def test_build_blurred_content_masks_pii_without_truncation() -> None:
    """完整脱敏正文：PII 掩码但不截断（区别于摘要的 160 字符上限）。"""
    from app.schemas.dream import build_blurred_content

    long_text = "I met john.doe@example.com in the dream. " * 10
    blurred = build_blurred_content(long_text)
    assert "john.doe@example.com" not in blurred
    assert "[removed]" in blurred
    assert len(blurred) > 160  # 掩码后仍完整保留，不做摘要截断
    # 正文为空时回退片段拼接；均为空返回空串
    assert build_blurred_content("", ["A broken clock. ", "Falling stairs."]) == (
        "A broken clock. Falling stairs."
    )
    assert build_blurred_content("", []) == ""
    # 正文与片段并存：正文在前、片段空格连接在后，一并掩码
    both = build_blurred_content("I met john.doe@example.com.", ["a falling star "])
    assert "john.doe@example.com" not in both
    assert "a falling star" in both
    assert both.startswith("I met")


# ---------------------------------------------------------------------------
# sanitize_dream：标题/摘要 PII 复核兜底（第二道，幂等）
# ---------------------------------------------------------------------------


async def test_sanitize_dream_redacts_title_and_summary(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user = await make_user(session_factory, "sanitize@example.com")
    dream = await make_dream(
        session_factory,
        user.id,
        title="Coffee with john.doe@example.com",
        summary="Please call 212-555-0143 tonight.",
    )
    await runner.TASK_REGISTRY["sanitize_dream"](
        {}, dream.id, session_factory=session_factory
    )
    async with session_factory() as session:
        row = await session.scalar(select(Dream).where(Dream.id == dream.id))
        assert row is not None
        assert "john.doe@example.com" not in row.title
        assert "[removed]" in row.title
        assert "212-555-0143" not in row.summary_blurred
        assert "[removed]" in row.summary_blurred


async def test_sanitize_dream_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    user = await make_user(session_factory, "sanitize2@example.com")
    dream = await make_dream(
        session_factory,
        user.id,
        title="Flying over the ocean",
        summary="I was flying over the ocean.",
    )
    for _ in range(2):
        await runner.TASK_REGISTRY["sanitize_dream"](
            {}, dream.id, session_factory=session_factory
        )
    async with session_factory() as session:
        row = await session.scalar(select(Dream).where(Dream.id == dream.id))
        assert row is not None
        assert row.title == "Flying over the ocean"
        assert row.summary_blurred == "I was flying over the ocean."


async def test_sanitize_dream_tolerates_missing_title(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """标题可空（用户未填）：无标题时跳过标题掩码，不抛 TypeError。"""
    user = await make_user(session_factory, "sanitize3@example.com")
    dream = await make_dream(
        session_factory,
        user.id,
        title=None,
        summary="Please call 212-555-0143 tonight.",
    )
    await runner.TASK_REGISTRY["sanitize_dream"](
        {}, dream.id, session_factory=session_factory
    )
    async with session_factory() as session:
        row = await session.scalar(select(Dream).where(Dream.id == dream.id))
        assert row is not None
        assert row.title is None
        assert "212-555-0143" not in row.summary_blurred


# ---------------------------------------------------------------------------
# runner：ARQ 投递 / 失败回退（REDIS_URL 非空走队列，空走进程内）
# ---------------------------------------------------------------------------


class FakeArqPool:
    """ARQ 连接池替身：记录 enqueue_job 调用，可注入失败。"""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.fail = fail

    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if self.fail:
            raise RuntimeError("redis down")
        self.calls.append((name, args, kwargs))
        return None


@pytest.fixture
def probe_task() -> Any:
    """注册临时探针任务并收集调用；测试结束从注册表移除。"""
    calls: list[dict] = []

    async def probe(ctx: dict, **kwargs: Any) -> None:
        calls.append(kwargs)

    runner.register_task("unit_probe")(probe)
    yield probe, calls
    runner.TASK_REGISTRY.pop("unit_probe", None)


async def test_run_in_background_enqueues_via_arq(
    monkeypatch: pytest.MonkeyPatch, probe_task: Any
) -> None:
    _, calls = probe_task
    pool = FakeArqPool()
    monkeypatch.setattr(settings, "redis_url", "redis://localhost:6379/0")
    monkeypatch.setattr(runner, "_arq_pool", pool)

    bg = BackgroundTasks()
    runner.run_in_background(bg, "unit_probe", dream_id="abc")
    assert not calls
    await _drain(bg)
    assert len(pool.calls) == 1
    name, _args, kwargs = pool.calls[0]
    assert name == "unit_probe"
    assert kwargs == {"dream_id": "abc"}
    assert not calls  # 未回退进程内执行


async def test_run_in_background_falls_back_to_inline(
    monkeypatch: pytest.MonkeyPatch, probe_task: Any
) -> None:
    _, calls = probe_task
    pool = FakeArqPool(fail=True)
    monkeypatch.setattr(settings, "redis_url", "redis://localhost:6379/0")
    monkeypatch.setattr(runner, "_arq_pool", pool)

    bg = BackgroundTasks()
    runner.run_in_background(bg, "unit_probe", dream_id="abc")
    await _drain(bg)
    assert not pool.calls
    assert calls == [{"dream_id": "abc"}]  # 回退进程内执行，任务不丢


async def test_run_in_background_unknown_task_ignored() -> None:
    bg = BackgroundTasks()
    runner.run_in_background(bg, "no_such_task")
    assert not bg.tasks


# ---------------------------------------------------------------------------
# worker：注册表批量注册 + 重试参数来自配置
# ---------------------------------------------------------------------------


def test_worker_settings_registers_all_tasks() -> None:
    names = {fn.__name__ for fn in WorkerSettings.functions}
    assert {
        "interpret_dream",
        "extract_dream_tags",
        "send_verification_email",
        "process_report",
        "sanitize_dream",
        "embed_dream",
        "purge_expired_deleted_accounts",
    } <= names
    assert WorkerSettings.max_tries == settings.task_max_retries + 1


def test_web_entry_import_registers_all_tasks() -> None:
    """回归：web 进程（app.main）导入后 TASK_REGISTRY 必须包含全部任务。

    曾因 app.main 未导入邮件/隐私任务模块，dev 无 Redis（进程内 BackgroundTasks）时
    run_in_background 按名查不到任务而静默跳过 —— 表现为不发欢迎/验证/注销邮件、
    不做 PII 脱敏。用子进程获取干净导入图，避免同进程内其他测试已导入任务模块
    造成的假阳性。
    """
    code = (
        "import app.main; "
        "from app.tasks.runner import TASK_REGISTRY; "
        "print('TASKS=' + repr(sorted(TASK_REGISTRY)))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    line = next(ln for ln in result.stdout.splitlines() if ln.startswith("TASKS="))
    names = set(ast.literal_eval(line.removeprefix("TASKS=")))
    assert {
        "send_verification_email",
        "send_welcome_email",
        "send_account_deleted_email",
        "sanitize_dream",
        "interpret_dream",
        "extract_dream_tags",
        "process_report",
        "embed_dream",
        "purge_expired_deleted_accounts",
    } <= names


# ---------------------------------------------------------------------------
# retention：账号注销冷静期到期物理清除
# ---------------------------------------------------------------------------


async def test_purge_expired_account_removes_data_and_allows_reregister(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    register_payload: dict[str, Any],
) -> None:
    """冷静期外账号：级联清除全部个人数据、保留账本、埋点置空、邮箱可重注册。"""
    email = register_payload["email"]
    tokens = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    resp = await client.post("/api/v1/account/delete", headers=headers)
    assert resp.status_code == 200, resp.text

    async with session_factory() as session:
        owner_id = await session.scalar(select(User.id).where(User.email == email))
        assert owner_id is not None
        # 注销后模拟冷静期内残留的关联数据（注销接口已即时删除分享卡片，
        # 这里直接造数，直接检验 purge 的级联口径）
        dream = Dream(
            user_id=owner_id,
            title="Old dream",
            content="content",
            summary_blurred="summary",
            emotion_primary=Emotion.calm,
            emotion_intensity=2,
            occurred_at=utc_now(),
        )
        session.add(dream)
        await session.flush()
        session.add(ShareCard(dream_id=dream.id, token="token-purge-cascade"))
        session.add(
            LlmCall(
                task="interpretation",
                tier="medium",
                model="mock-medium",
                prompt_version="v1",
                status="ok",
                attempt=1,
                user_id=owner_id,
                dream_id=dream.id,
            )
        )
        session.add(
            EventLog(event_name="dream_create", user_id=owner_id, occurred_at=utc_now(), props={})
        )
        # 回拨 deleted_at 到冷静期之外（40 天前）
        await session.execute(
            update(User)
            .where(User.id == owner_id)
            .values(deleted_at=utc_now() - timedelta(days=40))
        )
        await session.commit()

    purged = await purge_expired_accounts(session_factory=session_factory)
    assert purged == 1

    async with session_factory() as session:
        assert await session.scalar(select(User).where(User.email == email)) is None
        assert await session.scalar(select(Dream).where(Dream.user_id == owner_id)) is None
        assert (
            await session.scalar(
                select(ShareCard).where(ShareCard.token == "token-purge-cascade")
            )
            is None
        )
        # llm_calls 保留：账本独立于业务删除
        assert (
            await session.scalar(select(LlmCall).where(LlmCall.user_id == owner_id)) is not None
        )
        # event_logs 保留但 user_id 置空（ON DELETE SET NULL 口径）
        event = await session.scalar(
            select(EventLog).where(EventLog.event_name == "dream_create")
        )
        assert event is not None and event.user_id is None

    # 邮箱已释放：同一邮箱可重新注册
    again = await client.post("/api/v1/auth/register", json=register_payload)
    assert again.status_code == 201, again.text


async def test_purge_keeps_account_within_grace(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    register_payload: dict[str, Any],
) -> None:
    """冷静期内账号保留；grace_days=0 覆盖时（dev 手动触发）立即清除。"""
    email = register_payload["email"]
    tokens = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    resp = await client.post("/api/v1/account/delete", headers=headers)
    assert resp.status_code == 200, resp.text

    # 默认冷静期 30 天：刚注销不应被清除
    assert await purge_expired_accounts(session_factory=session_factory) == 0
    async with session_factory() as session:
        row = await session.scalar(select(User).where(User.email == email))
        assert row is not None and row.deleted_at is not None

    # grace_days=0（跳过冷静期）→ 立即清除
    assert await purge_expired_accounts(session_factory=session_factory, grace_days=0) == 1
    async with session_factory() as session:
        assert await session.scalar(select(User).where(User.email == email)) is None
