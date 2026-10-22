"""里程碑 6 解读链路测试（文档「三、2 / 四、5 / 六、3 / 九、3」）。

- API 流程：202→ready 主链路、409 冲突、404 所有权隔离、regenerate 版本管理、
  feedback upsert；
- 配额：成功解读次数口径（同一梦境的 regenerate 同样占 1 次，失败不占）；
- 过时标记：解读后编辑正文/片段 → is_stale=True；重新生成 / 仅改可见性 / 存量
  NULL 指纹 → False；
- 安全模式：L1 仅心理学轨道、L2 中断解读 + safety_events 回填 analysis_id；
- 校验器单测：语言 / confidence 降级 / lens 过滤 / 默认 sources /
  LLM 自报不可信 / safety-only 形状；
- 失败态：校验重试耗尽 → failed → 重试走 create。
"""

import json
import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models import (
    ANALYSIS_STATUS_READY,
    AnalysisFeedback,
    DreamAnalysis,
    EventLog,
    SafetyEvent,
)
from app.services.analysis.lens_registry import default_lens_ids, psychology_only_ids
from app.services.analysis.prompts import PROMPT_VERSION
from app.services.analysis.schema import (
    DEFAULT_SYMBOL_SOURCE,
    DISCLAIMER,
    SCHEMA_VERSION,
    InterpretationLlmOut,
    Lens,
    disclaimer_for,
)
from app.services.analysis.validator import (
    ValidationFailure,
    build_safety_only_payload,
    validate_and_build,
)
from app.services.llm.provider import _MOCK_INTERPRETATION, LlmCompletion, MockLlmProvider
from app.services.safety.guardrail import (
    FLAG_DISTRESS,
    FLAG_NONE,
    SafetyLevel,
    SafetyVerdict,
)

BENIGN_CONTENT = "I was flying over the ocean and saw a snake."
HIGH_RISK_CONTENT = "I've been thinking about suicide every day this week."
L1_CONTENT = "I keep having panic attacks in my dreams lately."


async def create_dream(
    client: AsyncClient, headers: dict[str, str], content: str
) -> dict:
    resp = await client.post(
        "/api/v1/dreams",
        json={
            "content": content,
            "emotion_primary": "sad",
            "emotion_intensity": 3,
            "visibility": "community",
            "tags": ["dream"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def start_analysis(
    client: AsyncClient,
    headers: dict[str, str],
    dream_id: str,
    language: str | None = None,
) -> dict:
    params = {"language": language} if language is not None else None
    resp = await client.post(
        f"/api/v1/dreams/{dream_id}/analysis", headers=headers, params=params
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def fetch_analysis(
    client: AsyncClient, headers: dict[str, str], dream_id: str
) -> dict:
    resp = await client.get(f"/api/v1/dreams/{dream_id}/analysis", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


async def register_other_user(
    client: AsyncClient, register_payload: dict, email: str
) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/register", json=dict(register_payload, email=email))
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def background_to_test_db(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """后台任务 interpret_dream 延迟读取 app.db.session.AsyncSessionLocal，指向测试库。"""
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)


# ---------------------------------------------------------------------------
# API 流程
# ---------------------------------------------------------------------------


async def test_create_analysis_202_then_ready(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """202 返回 pending；后台任务完成后 GET 为 ready 且 payload 合法。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    body = await start_analysis(client, auth_headers, dream["id"])
    assert body["status"] == "pending"
    assert body["payload"] is None
    assert body["is_current"] is False
    assert body["version"] == 1

    # ASGITransport 下后台任务在响应返回前已完成，可直接断言最终态
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["is_current"] is True
    assert data["model_used"]
    assert data["prompt_version"] == PROMPT_VERSION
    payload = data["payload"]
    assert payload is not None
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["disclaimer"] == DISCLAIMER  # 服务端注入，出现率 100%
    assert payload["safety"] == {"flag": "none", "flag_type": None, "handled": True}
    assert payload["fortune_hint"] is not None  # 服务端权威保留
    assert {l["lens_id"] for l in payload["lenses"]} == set(default_lens_ids())

    async with session_factory() as session:
        events = list(
            (
                await session.scalars(
                    select(EventLog).where(EventLog.event_name == "analysis_request")
                )
            ).all()
        )
    assert len(events) == 1


async def test_create_analysis_language_snapshot(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """query language 快照进 DreamAnalysis.language，且做 BCP-47 归一化（zh→zh-CN）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"], language="zh")

    async with session_factory() as session:
        analysis = (
            await session.scalars(
                select(DreamAnalysis).where(
                    DreamAnalysis.dream_id == uuid.UUID(dream["id"])
                )
            )
        ).one()
    assert analysis.language == "zh-CN"


async def test_create_analysis_language_defaults_to_user(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """未带 language：快照回退用户默认（en-US）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])

    async with session_factory() as session:
        analysis = (
            await session.scalars(
                select(DreamAnalysis).where(
                    DreamAnalysis.dream_id == uuid.UUID(dream["id"])
                )
            )
        ).one()
    assert analysis.language == "en-US"


async def test_create_twice_conflicts_409(
    client: AsyncClient, auth_headers: dict[str, str], background_to_test_db: None
) -> None:
    """已有 pending/ready 解读时重复发起 → 409 analysis_exists。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    resp = await client.post(f"/api/v1/dreams/{dream['id']}/analysis", headers=auth_headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "analysis_exists"


async def test_analysis_not_visible_to_others(
    client: AsyncClient,
    auth_headers: dict[str, str],
    register_payload: dict,
) -> None:
    """非本人资源一律 404（不泄露存在性）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    other_headers = await register_other_user(client, register_payload, "other@example.com")
    for method in ("get", "post"):
        resp = await getattr(client, method)(
            f"/api/v1/dreams/{dream['id']}/analysis", headers=other_headers
        )
        assert resp.status_code == 404
        assert resp.json()["detail"] == "dream_not_found"


async def test_get_analysis_404_when_none(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """尚无解读时 GET → 404 analysis_not_found。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    resp = await client.get(f"/api/v1/dreams/{dream['id']}/analysis", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "analysis_not_found"


async def test_regenerate_switches_current_version(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """重新生成新增 v2 并切换 current；v1 保留且失效（支撑重生成率指标）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 202, resp.text
    assert resp.json()["version"] == 2

    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["version"] == 2
    assert data["status"] == "ready"

    async with session_factory() as session:
        rows = list(
            (
                await session.scalars(
                    select(DreamAnalysis).where(
                        DreamAnalysis.dream_id == uuid.UUID(dream["id"])
                    )
                )
            ).all()
        )
    assert len(rows) == 2
    by_version = {r.version: r for r in rows}
    assert by_version[1].is_current is False
    assert by_version[1].status == ANALYSIS_STATUS_READY
    assert by_version[2].is_current is True
    assert by_version[2].status == ANALYSIS_STATUS_READY


async def test_regenerate_without_analysis_conflicts(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """无既有解读时 regenerate → 409 no_analysis_to_regenerate。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "no_analysis_to_regenerate"


async def test_regenerate_while_pending_conflicts(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """解读进行中（pending current）regenerate → 409 analysis_in_progress。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    async with session_factory() as session:
        session.add(
            DreamAnalysis(
                dream_id=uuid.UUID(dream["id"]),
                version=1,
                is_current=True,
                status="pending",
                schema_version=SCHEMA_VERSION,
                prompt_version=PROMPT_VERSION,
                lens_set="none",
            )
        )
        await session.commit()
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "analysis_in_progress"


async def test_get_analysis_returns_pending_version_while_regenerating(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """重新生成进行中：GET 返回 pending 新版本（而非旧 current），供前端继续轮询。

    bug：新版本完成前不切换 current，若 GET 只返回旧 current，前端会误判生成已结束、
    停止轮询，导致旧语言解读一直不更新（需手动刷新）。
    """
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    async with session_factory() as session:
        session.add_all(
            [
                DreamAnalysis(
                    dream_id=uuid.UUID(dream["id"]),
                    version=1,
                    is_current=True,
                    status=ANALYSIS_STATUS_READY,
                    schema_version=SCHEMA_VERSION,
                    prompt_version=PROMPT_VERSION,
                    lens_set="none",
                    language="en-US",
                ),
                DreamAnalysis(
                    dream_id=uuid.UUID(dream["id"]),
                    version=2,
                    is_current=False,
                    status="pending",
                    schema_version=SCHEMA_VERSION,
                    prompt_version=PROMPT_VERSION,
                    lens_set="none",
                    language="zh-CN",
                ),
            ]
        )
        await session.commit()

    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["version"] == 2
    assert data["status"] == "pending"
    assert data["language"] == "zh-CN"


async def test_daily_quota_blocks_new_dream(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """达到每日配额后，对新梦境发起解读 → 429 analysis_quota_exceeded。"""
    monkeypatch.setattr(settings, "analysis_daily_quota", 1)
    d1 = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, d1["id"])
    d2 = await create_dream(client, auth_headers, "I was walking in a quiet forest.")
    resp = await client.post(f"/api/v1/dreams/{d2['id']}/analysis", headers=auth_headers)
    assert resp.status_code == 429
    assert resp.json()["detail"] == "analysis_quota_exceeded"


async def test_regenerate_charged_quota(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """配额口径为成功解读次数：同一梦境解读 1 次 + 重新生成 1 次共占 2 次配额。"""
    monkeypatch.setattr(settings, "analysis_daily_quota", 2)
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])  # 第 1 次（ready）
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 202, resp.text  # 第 2 次仍在配额内
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["version"] == 2
    assert data["status"] == "ready"

    # 两次已耗尽配额 → 再发起（新梦境）→ 429
    d2 = await create_dream(client, auth_headers, "I was walking in a quiet forest.")
    resp = await client.post(f"/api/v1/dreams/{d2['id']}/analysis", headers=auth_headers)
    assert resp.status_code == 429
    assert resp.json()["detail"] == "analysis_quota_exceeded"

    # 耗尽后重新生成同样被拒（配额检查在发起时）
    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 429
    assert resp.json()["detail"] == "analysis_quota_exceeded"


# ---------------------------------------------------------------------------
# 过时标记（is_stale，编辑联动）
# ---------------------------------------------------------------------------


async def test_is_stale_after_content_edit_then_regenerate(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
) -> None:
    """编辑正文 → is_stale=True；重新生成基于新内容 → is_stale=False。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["is_stale"] is False

    resp = await client.patch(
        f"/api/v1/dreams/{dream['id']}",
        json={"content": "I was swimming with whales in a starlit sea."},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["is_stale"] is True

    resp = await client.post(
        f"/api/v1/dreams/{dream['id']}/analysis/regenerate", headers=auth_headers
    )
    assert resp.status_code == 202, resp.text
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["version"] == 2
    assert data["is_stale"] is False


async def test_is_stale_after_fragment_edit(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
) -> None:
    """编辑片段同样使解读过时（指纹覆盖正文 + 片段）。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["is_stale"] is False

    resp = await client.patch(
        f"/api/v1/dreams/{dream['id']}",
        json={"fragments": [{"text": "A new fragment about a red door."}]},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["is_stale"] is True


async def test_is_stale_false_on_visibility_only_edit(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
) -> None:
    """仅切换可见性（不改正文/片段）→ 解读仍不过时。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    resp = await client.patch(
        f"/api/v1/dreams/{dream['id']}", json={"visibility": "private"}, headers=auth_headers
    )
    assert resp.status_code == 200, resp.text
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["is_stale"] is False


async def test_is_stale_false_for_legacy_null_hash(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """存量解读（迁移前落库，content_hash 为 NULL）视为不过时。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    async with session_factory() as session:
        session.add(
            DreamAnalysis(
                dream_id=uuid.UUID(dream["id"]),
                version=1,
                is_current=True,
                status=ANALYSIS_STATUS_READY,
                schema_version=SCHEMA_VERSION,
                prompt_version=PROMPT_VERSION,
                lens_set="none",
                language="en-US",
                # 不写 content_hash：模拟 0021 迁移前的存量行
            )
        )
        await session.commit()
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["is_stale"] is False


async def test_feedback_upsert(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """重复反馈覆盖同一行（upsert），不产生第二条记录。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    body = await start_analysis(client, auth_headers, dream["id"])
    analysis_id = body["id"]  # pending 行即最终 current 行

    resp = await client.post(
        f"/api/v1/analyses/{analysis_id}/feedback", json={"helpful": True}, headers=auth_headers
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        f"/api/v1/analyses/{analysis_id}/feedback",
        json={"helpful": False, "reason_code": "wrong_tone"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["helpful"] is False

    async with session_factory() as session:
        rows = list((await session.scalars(select(AnalysisFeedback))).all())
    assert len(rows) == 1
    assert rows[0].analysis_id == uuid.UUID(analysis_id)
    assert rows[0].helpful is False
    assert rows[0].reason_code == "wrong_tone"


async def test_feedback_not_visible_to_others(
    client: AsyncClient,
    auth_headers: dict[str, str],
    register_payload: dict,
    background_to_test_db: None,
) -> None:
    """对他人解读提交反馈 → 404 analysis_not_found。"""
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    body = await start_analysis(client, auth_headers, dream["id"])
    other_headers = await register_other_user(client, register_payload, "other2@example.com")
    resp = await client.post(
        f"/api/v1/analyses/{body['id']}/feedback", json={"helpful": True}, headers=other_headers
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "analysis_not_found"


# ---------------------------------------------------------------------------
# 安全模式
# ---------------------------------------------------------------------------


async def test_l2_content_interrupts_with_safety_only(
    client: AsyncClient,
    auth_headers: dict[str, str],
    session_factory: async_sessionmaker[AsyncSession],
    background_to_test_db: None,
) -> None:
    """L2 高风险：中断解读（不调 LLM），safety_events 回填 analysis_id。"""
    dream = await create_dream(client, auth_headers, HIGH_RISK_CONTENT)
    body = await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["lens_set"] == "none"
    assert data["model_used"] is None  # 未调用 LLM
    payload = data["payload"]
    assert payload is not None
    assert payload["lenses"] == []
    assert payload["themes"] == []
    assert payload["fortune_hint"] is None
    assert payload["safety"] == {
        "flag": "self_harm",
        "flag_type": "self_harm",
        "handled": True,
    }
    assert payload["disclaimer"] == DISCLAIMER

    # 建梦境时 1 条（无 analysis_id）+ 解读中断 1 条（回填 analysis_id）
    async with session_factory() as session:
        events = list(
            (
                await session.scalars(
                    select(SafetyEvent).where(
                        SafetyEvent.dream_id == uuid.UUID(dream["id"])
                    )
                )
            ).all()
        )
    assert len(events) == 2
    assert any(e.analysis_id == uuid.UUID(body["id"]) for e in events)
    assert any(e.analysis_id is None for e in events)


async def test_l1_content_limits_to_psychology_track(
    client: AsyncClient, auth_headers: dict[str, str], background_to_test_db: None
) -> None:
    """L1 困扰：仅心理学轨道，命理轨道与 fortune_hint 回避，flag=distress。"""
    dream = await create_dream(client, auth_headers, L1_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["lens_set"] == ",".join(psychology_only_ids())
    payload = data["payload"]
    assert payload is not None
    assert payload["safety"]["flag"] == "distress"
    assert payload["fortune_hint"] is None
    assert {l["track"] for l in payload["lenses"]} == {"psychology"}
    assert {l["lens_id"] for l in payload["lenses"]} == set(psychology_only_ids())


def test_lens_set_fits_column_width() -> None:
    """视角集合必须放得进 lens_set 列宽。

    回归：新增 symbolic_zhougong / astrology 后默认集合达 72 字符，超过原 varchar(64)，
    PostgreSQL 在 INSERT 阶段直接报错（SQLite 不校验长度，测试本地无感）。
    """
    column_length = DreamAnalysis.__table__.c.lens_set.type.length
    assert column_length is not None
    for lens_set in (default_lens_ids(), psychology_only_ids(), ("none",)):
        assert len(",".join(lens_set)) <= column_length


# ---------------------------------------------------------------------------
# 校验器单测
# ---------------------------------------------------------------------------


def _mock_out() -> InterpretationLlmOut:
    return InterpretationLlmOut.model_validate_json(json.dumps(_MOCK_INTERPRETATION))


def test_validator_language_rejected() -> None:
    """非 en-US 输出（非 ASCII 占比超阈值）→ ValidationFailure("language")。"""
    out = _mock_out()
    zh = "这个梦可能与现实生活中的某种感受存在关联，这里仅提供一种可能的解读方向"
    out.themes[0].name = "坠落"
    out.themes[0].summary = zh
    for lens in out.lenses:
        lens.hypothesis = zh
        lens.evidence = [zh, zh]
    out.questions = [zh, zh]
    with pytest.raises(ValidationFailure) as exc:
        validate_and_build(
            out,
            verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
            allowed_lens_ids=default_lens_ids(),
        )
    assert exc.value.reason == "language"


def test_validator_language_zh_not_misrejected() -> None:
    """同一段中文输出：language="zh-CN" 下不被语言校验误杀，且注入中文 disclaimer。"""
    out = _mock_out()
    zh = "这个梦可能与现实生活中的某种感受存在关联，这里仅提供一种可能的解读方向"
    out.themes[0].name = "坠落"
    out.themes[0].summary = zh
    for lens in out.lenses:
        lens.hypothesis = zh
        lens.evidence = [zh, zh]
    out.questions = [zh, zh]
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
        language="zh-CN",
    )
    assert payload["disclaimer"] == disclaimer_for("zh-CN")


def test_validator_language_zh_tolerates_english_tokens() -> None:
    """中文输出夹带英文 token（symbol.name / lens_id / area / timeframe / source.title）
    不被误判 language 失败：语言检查只扫句子级字段。"""
    out = _mock_out()
    zh = "这个梦可能与现实生活中的某种感受存在关联，这里仅提供一种可能的解读方向"
    # 句子级字段全部中文
    out.themes[0].summary = zh
    for lens in out.lenses:
        lens.hypothesis = zh
        if lens.evidence:
            lens.evidence = [zh]
        for source in lens.sources:
            source.note = zh
    for symbol in out.symbols:
        symbol.personal_meaning = zh
        symbol.cultural_meaning = zh
    for aspect in out.fortune_hint.aspects:
        aspect.hint = zh
    for link in out.links_to_waking_life:
        link.link = zh
    out.questions = [zh]
    # 天然英文 / 拉丁的字段保持英文（name / lens_id / area / timeframe / source.title）
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
        language="zh-CN",
    )
    assert payload["disclaimer"] == disclaimer_for("zh-CN")


def test_validator_confidence_preserved() -> None:
    """confidence=high 保留不降级（v3.4 起放开 high 限制）。"""
    out = _mock_out()
    out.lenses[0].confidence = "high"  # psychodynamic（psychology 轨）
    out.lenses[5].confidence = "high"  # metaphysical_wuxing（metaphysical 轨）
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
    )
    by_id = {l["lens_id"]: l for l in payload["lenses"]}
    assert by_id["psychodynamic"]["confidence"] == "high"
    assert by_id["metaphysical_wuxing"]["confidence"] == "high"


def test_validator_registry_overrides_llm_track_and_label() -> None:
    """track 与 label 以注册表为准，LLM 不可自报轨道。"""
    out = _mock_out()
    out.lenses[4].track = "psychology"  # astrology 自报 psychology
    out.lenses[4].label = "Fake label"
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
    )
    entry = {l["lens_id"]: l for l in payload["lenses"]}["astrology"]
    assert entry["track"] == "symbolic"
    assert entry["label"] == "Astrological Symbolism lens"


def test_validator_drops_unregistered_and_disallowed() -> None:
    """未注册 lens_id 与未启用视角一律不渲染（文档「四、10」）。"""
    out = _mock_out()
    out.lenses.append(
        Lens(
            lens_id="tarot_symbol",
            track="symbolic",
            label="Tarot",
            hypothesis="a made-up lens",
            confidence="low",
        )
    )
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=psychology_only_ids(),
    )
    assert {l["lens_id"] for l in payload["lenses"]} == set(psychology_only_ids())


def test_validator_symbolic_default_sources() -> None:
    """symbolic 条目缺 sources 时补默认诠释局限标注。"""
    out = _mock_out()
    out.lenses[4].sources = []
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
    )
    entry = {l["lens_id"]: l for l in payload["lenses"]}["astrology"]
    assert entry["sources"] == [DEFAULT_SYMBOL_SOURCE]


def test_validator_llm_safety_not_trusted() -> None:
    """safety 以服务端 detect_safety 为准：LLM 自报 distress 被忽略。"""
    out = _mock_out()
    out.safety.flag = "distress"
    out.safety.flag_type = "distress"
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L0, FLAG_NONE),
        allowed_lens_ids=default_lens_ids(),
    )
    assert payload["safety"]["flag"] == "none"


def test_validator_l1_trims_symbolic_and_fortune() -> None:
    """flag != none：symbolic 视角与 fortune_hint 丢弃（L1 困扰回避命理）。"""
    out = _mock_out()
    payload = validate_and_build(
        out,
        verdict=SafetyVerdict(SafetyLevel.L1, FLAG_DISTRESS),
        allowed_lens_ids=psychology_only_ids(),
    )
    assert {l["track"] for l in payload["lenses"]} == {"psychology"}
    assert payload["fortune_hint"] is None
    assert payload["safety"]["flag"] == "distress"


def test_build_safety_only_payload_shape() -> None:
    """L2 中断 payload：无解读内容，仅安全引导 + disclaimer。"""
    payload = build_safety_only_payload("self_harm")
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["lenses"] == []
    assert payload["themes"] == []
    assert payload["symbols"] == []
    assert payload["fortune_hint"] is None
    assert payload["questions"] == []
    assert payload["safety"] == {
        "flag": "self_harm",
        "flag_type": "self_harm",
        "handled": True,
    }
    assert payload["disclaimer"] == DISCLAIMER


# ---------------------------------------------------------------------------
# 失败态与重试
# ---------------------------------------------------------------------------


class _InvalidOutputProvider:
    """恒返回不合规输出的 Provider：触发校验重试耗尽 → failed。"""

    async def complete(
        self,
        *,
        task: str,
        model: str,
        messages: list[dict[str, str]],
        timeout_seconds: float,
    ) -> LlmCompletion:
        content = json.dumps(
            {
                "schema_version": "1.0",
                "themes": [
                    {"name": "omen", "weight": "high", "summary": "this dream predicts death"}
                ],
                "lenses": [],
                "symbols": [],
                "fortune_hint": None,
                "links_to_waking_life": [],
                "questions": [],
            }
        )
        return LlmCompletion(content=content, prompt_tokens=10, completion_tokens=10)


async def test_validation_exhausted_marks_failed_then_retry(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """校验重试耗尽 → failed；failed 不挡 create，恢复 Provider 后重试成功。"""
    import app.services.llm.provider as provider_mod

    monkeypatch.setattr(provider_mod, "_provider", _InvalidOutputProvider())
    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "failed"
    assert data["payload"] is None
    assert data["is_current"] is True  # failed 仍为 current，供前端展示重试入口

    monkeypatch.setattr(provider_mod, "_provider", None)  # 恢复按配置构建（mock）
    resp = await client.post(f"/api/v1/dreams/{dream['id']}/analysis", headers=auth_headers)
    assert resp.status_code == 202, resp.text
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert data["payload"] is not None
    assert data["version"] == 2


# ---------------------------------------------------------------------------
# 分级超时
# ---------------------------------------------------------------------------


class _TimeoutRecordingProvider:
    """记录 timeout_seconds 后委托 MockLlmProvider（断言解读任务使用专用超时）。"""

    def __init__(self) -> None:
        self.timeouts: list[float] = []
        self._inner = MockLlmProvider()

    async def complete(self, **kwargs: Any) -> LlmCompletion:
        self.timeouts.append(kwargs["timeout_seconds"])
        return await self._inner.complete(**kwargs)


async def test_interpretation_uses_dedicated_timeout(
    client: AsyncClient,
    auth_headers: dict[str, str],
    background_to_test_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """解读任务传 settings.llm_timeout_interpretation_seconds（而非全局超时）。"""
    import app.services.llm.provider as provider_mod

    monkeypatch.setattr(settings, "llm_timeout_seconds", 20.0)
    monkeypatch.setattr(settings, "llm_timeout_interpretation_seconds", 77.0)
    recording = _TimeoutRecordingProvider()
    monkeypatch.setattr(provider_mod, "_provider", recording)

    dream = await create_dream(client, auth_headers, BENIGN_CONTENT)
    await start_analysis(client, auth_headers, dream["id"])
    data = await fetch_analysis(client, auth_headers, dream["id"])
    assert data["status"] == "ready"
    assert recording.timeouts == [77.0]

    monkeypatch.setattr(provider_mod, "_provider", None)  # 恢复按配置构建（mock）
