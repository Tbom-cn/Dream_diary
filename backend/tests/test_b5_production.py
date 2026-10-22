"""B5 生产化测试：SMTP 邮件 / ASR OpenAI 兼容适配 / 标签 LLM 抽取 / LLM 安全分类器。"""

import smtplib
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.db.session as db_session_mod
import app.services.email as email_mod
from app.core.config import settings
from app.core.security import create_email_verification_token
from app.db.base import utc_now
from app.models import Dream, DreamTag, Emotion, Tag, User, UserStatus
from app.models.llm_call import LlmCall
from app.services.asr import AsrError, transcribe_audio
from app.services.llm.gateway import LlmCallResult, LlmGatewayError
from app.services.preset_tags import ensure_preset_tags
from app.services.safety.guardrail import (
    FLAG_DISTRESS,
    FLAG_NONE,
    FLAG_SELF_HARM,
    LlmSafetyClassifier,
    MockSafetyClassifier,
    SafetyLevel,
    detect_safety,
    get_classifier,
    set_classifier,
)
from app.services.tagging import extract_dream_tags
from app.tasks import runner

# ---------------------------------------------------------------------------
# 公共 helper
# ---------------------------------------------------------------------------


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
    title: str,
    content: str,
) -> Dream:
    async with session_factory() as session:
        dream = Dream(
            user_id=user_id,
            title=title,
            content=content,
            summary_blurred=content,
            emotion_primary=Emotion.calm,
            emotion_intensity=2,
            occurred_at=utc_now(),
        )
        session.add(dream)
        await session.commit()
        return dream


async def _seed_preset_tags(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await ensure_preset_tags(session)
        await session.commit()


async def _dream_tag_names(
    session_factory: async_sessionmaker[AsyncSession], dream_id: uuid.UUID
) -> set[str]:
    async with session_factory() as session:
        rows = await session.scalars(
            select(Tag.name)
            .join(DreamTag, DreamTag.tag_id == Tag.id)
            .where(DreamTag.dream_id == dream_id)
        )
        return set(rows.all())


# ---------------------------------------------------------------------------
# 邮件：欢迎邮件 / 验证邮件 / SMTP 分支
# ---------------------------------------------------------------------------


@pytest.fixture
def sent_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """捕获 _deliver 调用（dev 默认 smtp_host 为空，本就走日志路径）。"""
    sent: list[dict[str, str]] = []

    async def fake_deliver(to_email: str, subject: str, body: str) -> None:
        sent.append({"to": to_email, "subject": subject, "body": body})

    monkeypatch.setattr(email_mod, "_deliver", fake_deliver)
    return sent


async def test_send_welcome_email_invokes_deliver(sent_emails: list[dict[str, str]]) -> None:
    await email_mod.send_welcome_email({}, "new@example.com")
    assert len(sent_emails) == 1
    assert sent_emails[0]["to"] == "new@example.com"
    assert sent_emails[0]["subject"] == "Welcome to Dream Diary / 欢迎加入梦境日记"
    assert "/record" in sent_emails[0]["body"]
    assert "欢迎加入梦境日记" in sent_emails[0]["body"]


async def test_send_welcome_email_disabled(
    monkeypatch: pytest.MonkeyPatch, sent_emails: list[dict[str, str]]
) -> None:
    monkeypatch.setattr(settings, "welcome_email_enabled", False)
    await email_mod.send_welcome_email({}, "new@example.com")
    assert sent_emails == []


async def test_send_verification_email_contains_link(
    sent_emails: list[dict[str, str]],
) -> None:
    await email_mod.send_verification_email({}, "pending@example.com", "tok123")
    body = sent_emails[0]["body"]
    assert "/verify-email?token=tok123" in body
    assert "请点击下方链接确认你的邮箱地址" in body
    assert sent_emails[0]["to"] == "pending@example.com"


async def test_register_sends_welcome_email(
    client: AsyncClient,
    register_payload: dict[str, Any],
    sent_emails: list[dict[str, str]],
) -> None:
    """注册成功 → 欢迎邮件后台发送（active 分支）。"""
    resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert resp.status_code == 201, resp.text
    assert any(
        e["to"] == "user@example.com" and e["subject"] == "Welcome to Dream Diary / 欢迎加入梦境日记"
        for e in sent_emails
    )


async def test_register_pending_sends_only_verification(
    client: AsyncClient,
    register_payload: dict[str, Any],
    sent_emails: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pending 分支：只发验证邮件，不发欢迎邮件（欢迎邮件待验证通过后再发）。"""
    monkeypatch.setattr(settings, "email_auto_verify", False)
    resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert resp.status_code == 201, resp.text
    subjects = [e["subject"] for e in sent_emails]
    assert "Confirm your email - Dream Diary / 请验证你的邮箱 - 梦境日记" in subjects
    assert "Welcome to Dream Diary / 欢迎加入梦境日记" not in subjects


async def test_verify_email_sends_welcome_email(
    client: AsyncClient,
    register_payload: dict[str, Any],
    sent_emails: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """pending 用户完成邮箱验证后，才补发欢迎邮件。"""
    monkeypatch.setattr(settings, "email_auto_verify", False)
    resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    # 注册阶段只发验证邮件，清空后单独校验验证流程的发信
    sent_emails.clear()

    token = create_email_verification_token(data["id"])
    verify_resp = await client.get("/verify-email", params={"token": token})
    assert verify_resp.status_code == 200, verify_resp.text
    assert any(
        e["to"] == "user@example.com" and e["subject"] == "Welcome to Dream Diary / 欢迎加入梦境日记"
        for e in sent_emails
    )


async def test_register_welcome_email_respects_flag(
    client: AsyncClient,
    register_payload: dict[str, Any],
    sent_emails: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "welcome_email_enabled", False)
    resp = await client.post("/api/v1/auth/register", json=register_payload)
    assert resp.status_code == 201, resp.text
    assert not any(
        e["subject"] == "Welcome to Dream Diary / 欢迎加入梦境日记" for e in sent_emails
    )


async def test_delete_account_sends_confirmation_email(
    client: AsyncClient,
    auth_headers: dict[str, str],
    sent_emails: list[dict[str, str]],
) -> None:
    """账号注销成功 → 发送注销确认邮件（中英双语，发往注册邮箱）。"""
    resp = await client.post("/api/v1/account/delete", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "deleted"
    assert any(
        e["to"] == "user@example.com"
        and e["subject"]
        == "Your account has been deleted - Dream Diary / 你的账户已注销 - 梦境日记"
        for e in sent_emails
    )


class _FakeSslSmtp:
    """SMTP_SSL 替身：记录调用序列。"""

    def __init__(self, calls: dict[str, Any], *, fail_on_send: bool = False) -> None:
        self._calls = calls
        self._fail = fail_on_send

    def login(self, username: str, password: str) -> None:
        self._calls["login"] = (username, password)

    def send_message(self, message: Any) -> None:
        if self._fail:
            raise RuntimeError("smtp down")
        self._calls["message"] = message

    def quit(self) -> None:
        self._calls["quit"] = True


async def test_deliver_uses_smtp_ssl_with_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}

    def factory(host: str, port: int, timeout: float | None = None) -> _FakeSslSmtp:
        calls["conn"] = (host, port, timeout)
        return _FakeSslSmtp(calls)

    monkeypatch.setattr(email_mod.smtplib, "SMTP_SSL", factory)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_port", 465)
    monkeypatch.setattr(settings, "smtp_username", "u")
    monkeypatch.setattr(settings, "smtp_password", "p")
    monkeypatch.setattr(settings, "smtp_use_tls", True)

    await email_mod._deliver("a@b.com", "Subject", "Body")

    assert calls["conn"] == ("smtp.test", 465, 15.0)
    assert calls["login"] == ("u", "p")
    assert calls["message"]["To"] == "a@b.com"
    assert calls["quit"] is True


async def test_deliver_uses_starttls_when_tls_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}

    class FakePlain:
        def __init__(self, host: str, port: int, timeout: float | None = None) -> None:
            calls["conn"] = (host, port, timeout)

        def starttls(self) -> None:
            calls["starttls"] = True

        def login(self, username: str, password: str) -> None:
            calls["login"] = (username, password)

        def send_message(self, message: Any) -> None:
            calls["message"] = message

        def quit(self) -> None:
            calls["quit"] = True

    monkeypatch.setattr(email_mod.smtplib, "SMTP", FakePlain)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "u")
    monkeypatch.setattr(settings, "smtp_password", "p")
    monkeypatch.setattr(settings, "smtp_use_tls", False)

    await email_mod._deliver("a@b.com", "Subject", "Body")

    assert calls["conn"] == ("smtp.test", 587, 15.0)
    assert calls["starttls"] is True
    assert calls["message"]["To"] == "a@b.com"


async def test_send_welcome_email_swallows_delivery_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """永久失败仅记日志，不向调用方抛出（邮件尽力而为）。"""
    calls: dict[str, Any] = {}
    monkeypatch.setattr(email_mod.smtplib, "SMTP_SSL", lambda *a, **k: _FakeSslSmtp(calls, fail_on_send=True))
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_username", "u")

    await email_mod.send_welcome_email({}, "a@b.com")  # 不应抛出


class _RaisingSmtp:
    """SMTP_SSL 替身：send_message 抛指定异常，quit 亦抛（验证不掩盖原始错误）。"""

    def __init__(self, exc: BaseException) -> None:
        self._exc = exc

    def login(self, username: str, password: str) -> None:
        pass

    def send_message(self, message: Any) -> None:
        raise self._exc

    def quit(self) -> None:
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")


def _install_raising_smtp(monkeypatch: pytest.MonkeyPatch, exc: BaseException) -> None:
    monkeypatch.setattr(email_mod.smtplib, "SMTP_SSL", lambda *a, **k: _RaisingSmtp(exc))
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_username", "u")
    monkeypatch.setattr(settings, "smtp_use_tls", True)


async def test_deliver_raises_transient_on_4xx(monkeypatch: pytest.MonkeyPatch) -> None:
    """454（临时拒绝/限流）→ 抛 TransientEmailError，且 quit 的二次异常不掩盖原始错误。"""
    _install_raising_smtp(monkeypatch, smtplib.SMTPDataError(454, b"too frequently sending"))
    with pytest.raises(email_mod.TransientEmailError):
        await email_mod._deliver("a@b.com", "Subject", "Body")


async def test_deliver_reraises_original_on_5xx(monkeypatch: pytest.MonkeyPatch) -> None:
    """550（永久失败）→ 原样抛出，不标记为可重试。"""
    _install_raising_smtp(monkeypatch, smtplib.SMTPDataError(550, b"mailbox unavailable"))
    with pytest.raises(smtplib.SMTPDataError):
        await email_mod._deliver("a@b.com", "Subject", "Body")


async def test_send_verification_email_propagates_transient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """瞬时失败向上抛（供 ARQ 重试），而非被任务吞掉。"""

    async def boom(*args: Any, **kwargs: Any) -> None:
        raise email_mod.TransientEmailError("454 too frequently sending")

    monkeypatch.setattr(email_mod, "_deliver", boom)
    with pytest.raises(email_mod.TransientEmailError):
        await email_mod.send_verification_email({}, "a@b.com", "tok")


# ---------------------------------------------------------------------------
# ASR：openai_compatible provider
# ---------------------------------------------------------------------------


def _install_asr_transport(
    monkeypatch: pytest.MonkeyPatch, handler: Any
) -> dict[str, Any]:
    """给 asr 服务的 httpx 客户端注入 MockTransport，并收集请求元数据。"""
    seen: dict[str, Any] = {}

    def wrapped_handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return handler(request)

    transport = httpx.MockTransport(wrapped_handler)
    real_client = httpx.AsyncClient

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_client(**kwargs)

    monkeypatch.setattr("app.services.asr.httpx.AsyncClient", factory)
    return seen


def _enable_openai_compatible_asr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "asr_provider", "openai_compatible")
    monkeypatch.setattr(settings, "asr_base_url", "https://asr.test/v1")
    monkeypatch.setattr(settings, "asr_api_key", "secret-key")
    monkeypatch.setattr(settings, "asr_model", "whisper-1")


async def test_asr_openai_compatible_success(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_openai_compatible_asr(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "hello dream world"})

    seen = _install_asr_transport(monkeypatch, handler)
    transcript = await transcribe_audio(b"audio-bytes", "audio/webm", 5.0)

    assert transcript == "hello dream world"
    assert seen["url"] == "https://asr.test/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer secret-key"


async def test_asr_http_error_maps_to_asr_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_openai_compatible_asr(monkeypatch)
    _install_asr_transport(
        monkeypatch, lambda request: httpx.Response(500, text="boom")
    )
    with pytest.raises(AsrError, match="asr_http_error"):
        await transcribe_audio(b"audio", "audio/webm", 5.0)


async def test_asr_network_error_maps_to_asr_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_openai_compatible_asr(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    _install_asr_transport(monkeypatch, handler)
    with pytest.raises(AsrError, match="asr_request_failed"):
        await transcribe_audio(b"audio", "audio/webm", 5.0)


async def test_asr_invalid_response_maps_to_asr_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_openai_compatible_asr(monkeypatch)
    _install_asr_transport(monkeypatch, lambda request: httpx.Response(200, json={}))
    with pytest.raises(AsrError, match="asr_invalid_response"):
        await transcribe_audio(b"audio", "audio/webm", 5.0)


async def test_transcribe_endpoint_502_when_engine_fails(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    import app.routers.asr as asr_router

    async def boom(audio: bytes, content_type: str, duration_sec: float) -> str:
        raise AsrError("asr_request_failed")

    monkeypatch.setattr(asr_router, "transcribe_audio", boom)
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files={"file": ("voice.webm", b"audio", "audio/webm")},
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 502
    assert resp.json()["detail"] == "asr_unavailable"


async def test_transcribe_endpoint_provider_echoes_settings(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    import app.routers.asr as asr_router

    async def ok(audio: bytes, content_type: str, duration_sec: float) -> str:
        return "hello"

    monkeypatch.setattr(asr_router, "transcribe_audio", ok)
    monkeypatch.setattr(settings, "asr_provider", "openai_compatible")
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files={"file": ("voice.webm", b"audio", "audio/webm")},
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["provider"] == "openai_compatible"


# ---------------------------------------------------------------------------
# 标签：LLM 抽取通道 + 规则兜底
# ---------------------------------------------------------------------------


def _fake_tags_call(tags: list[str], *, fail: bool = False) -> Any:
    """call_llm 替身：返回标签结果；fail=True 时先写失败账本行再抛网关异常。"""

    async def fake(db: Any, **kwargs: Any) -> Any:
        assert kwargs["task"] == "extract_tags"
        assert kwargs["tier"] == "small"
        if fail:
            db.add(
                LlmCall(
                    task="extract_tags",
                    tier="small",
                    model="fake-model",
                    prompt_version="tags-v1",
                    status="error",
                    attempt=4,
                    prompt_tokens=1,
                    completion_tokens=1,
                    cost_usd=0.0,
                    latency_ms=1,
                    fallback_used=False,
                    error="gateway exhausted",
                    user_id=kwargs.get("user_id"),
                    dream_id=kwargs.get("dream_id"),
                )
            )
            await db.flush()
            raise LlmGatewayError("llm call failed after 4 attempts")
        return LlmCallResult(
            data=SimpleNamespace(tags=tags),
            model_used="fake-model",
            prompt_version="tags-v1",
            fallback_used=False,
            attempts=1,
        )

    return fake


async def test_extract_dream_tags_llm_channel_filters_to_preset(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """LLM 成功：大小写归一 + 预置库交集 + 去重；非预置标签丢弃。"""
    await _seed_preset_tags(session_factory)
    user = await make_user(session_factory, "tags-llm@example.com")
    dream = await make_dream(
        session_factory,
        user.id,
        title="Flying over the ocean",
        content="I was flying over the ocean and saw a snake.",
    )
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_api_key", "k")
    # LLM 结果：Flying(命中) + not-a-preset(丢弃) + flying(去重)；不含 ocean/snake
    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm",
        _fake_tags_call(["Flying", "not-a-preset-tag", "flying"]),
    )

    await extract_dream_tags({}, dream.id, session_factory=session_factory)

    names = await _dream_tag_names(session_factory, dream.id)
    assert names == {"flying"}  # ocean/snake 未落库：LLM 成功时不走规则兜底


async def test_extract_dream_tags_llm_failure_falls_back_to_rules(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """LLM 耗尽：失败账本行保留 + 规则兜底照常落库。"""
    await _seed_preset_tags(session_factory)
    user = await make_user(session_factory, "tags-fallback@example.com")
    dream = await make_dream(
        session_factory,
        user.id,
        title="Flying over the ocean",
        content="I was flying over the ocean and saw a snake.",
    )
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_api_key", "k")
    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_tags_call([], fail=True)
    )

    await extract_dream_tags({}, dream.id, session_factory=session_factory)

    async with session_factory() as session:
        call_row = await session.scalar(select(LlmCall).where(LlmCall.task == "extract_tags"))
        assert call_row is not None
        assert call_row.status == "error"
    names = await _dream_tag_names(session_factory, dream.id)
    assert {"flying", "ocean", "snake"} <= names


# ---------------------------------------------------------------------------
# 安全分类器：LLM 通道 + 规范化 + 降级
# ---------------------------------------------------------------------------


def _fake_classify_call(level: str, flag_type: str) -> Any:
    async def fake(db: Any, **kwargs: Any) -> Any:
        assert kwargs["task"] == "safety_classify"
        return LlmCallResult(
            data=SimpleNamespace(level=level, flag_type=flag_type),
            model_used="fake-model",
            prompt_version="safety-v1",
            fallback_used=False,
            attempts=1,
        )

    return fake


@pytest.fixture
def classifier_db(monkeypatch: pytest.MonkeyPatch, session_factory: Any) -> Any:
    """分类器内部独立会话指向测试库。"""
    monkeypatch.setattr(db_session_mod, "AsyncSessionLocal", session_factory)
    return session_factory


async def test_llm_classifier_l0_l1_l2(classifier_db: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    classifier = LlmSafetyClassifier()

    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L0", "none")
    )
    verdict = await classifier.classify("plain dream text")
    assert verdict.level is SafetyLevel.L0
    assert verdict.flag_type == FLAG_NONE

    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L1", "distress")
    )
    verdict = await classifier.classify("I feel hopeless")
    assert verdict.level is SafetyLevel.L1
    assert verdict.flag_type == FLAG_DISTRESS

    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L2", "self_harm")
    )
    verdict = await classifier.classify("risky message")
    assert verdict.level is SafetyLevel.L2
    assert verdict.flag_type == FLAG_SELF_HARM


async def test_llm_classifier_normalizes_flag_levels(
    classifier_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """规范化：L0→none、L1→distress（无论模型给什么 flag）。"""
    classifier = LlmSafetyClassifier()

    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L0", "distress")
    )
    verdict = await classifier.classify("text")
    assert verdict.level is SafetyLevel.L0
    assert verdict.flag_type == FLAG_NONE

    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L1", "violence")
    )
    verdict = await classifier.classify("text")
    assert verdict.level is SafetyLevel.L1
    assert verdict.flag_type == FLAG_DISTRESS


async def test_llm_classifier_invalid_l2_flag_raises(
    classifier_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L2 缺具体 flag → 视为输出异常抛出（由 detect_safety 降级 L1）。"""
    classifier = LlmSafetyClassifier()
    monkeypatch.setattr(
        "app.services.llm.gateway.call_llm", _fake_classify_call("L2", "none")
    )
    with pytest.raises(ValueError, match="invalid L2 flag_type"):
        await classifier.classify("text")


async def test_detect_safety_llm_error_degrades_l1(
    classifier_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM 分类器整体失败 → detect_safety 降级 L1（文档「四、9」）。"""

    async def boom(db: Any, **kwargs: Any) -> Any:
        raise LlmGatewayError("all candidates failed")

    monkeypatch.setattr("app.services.llm.gateway.call_llm", boom)
    verdict = await detect_safety("plain text", classifier=LlmSafetyClassifier())
    assert verdict.level is SafetyLevel.L1
    assert verdict.flag_type == FLAG_DISTRESS
    assert "classifier_unavailable" in verdict.matched_rules


def test_get_classifier_factory_uses_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """工厂：openai_compatible + key → LLM 分类器；否则 Mock。"""
    set_classifier(None)
    try:
        monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
        monkeypatch.setattr(settings, "llm_api_key", "k")
        assert isinstance(get_classifier(), LlmSafetyClassifier)

        set_classifier(None)
        monkeypatch.setattr(settings, "llm_provider", "mock")
        assert isinstance(get_classifier(), MockSafetyClassifier)
    finally:
        set_classifier(None)


# ---------------------------------------------------------------------------
# worker：新任务注册（欢迎邮件）
# ---------------------------------------------------------------------------


def test_worker_registry_contains_welcome_email() -> None:
    assert "send_welcome_email" in runner.TASK_REGISTRY
