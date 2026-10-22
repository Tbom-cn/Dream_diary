"""社区举报测试（验收标准：举报→处置全链路可回放）。

覆盖：举报受理与去重 409 / 双通道复审命中下架 / 阈值自动下架 /
未命中驳回 / 同目标 open 举报回填同一结论 / 目标不存在驳回 / 举报评论。
"""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.models import (
    CommunityComment,
    CommunityReport,
    Dream,
    ModerationStatus,
    ReportStatus,
)
from tests.conftest import register_user


async def create_dream(client: AsyncClient, headers: dict[str, str], **overrides: Any):
    """创建一条梦境（默认公开到社区），返回响应 JSON。"""
    payload = {
        "content": overrides.pop("content", "I was flying over the ocean."),
        "emotion_primary": overrides.pop("emotion_primary", "calm"),
        "emotion_intensity": overrides.pop("emotion_intensity", 2),
        "tags": overrides.pop("tags", []),
        "source": overrides.pop("source", "manual"),
        **overrides,
    }
    resp = await client.post("/api/v1/dreams", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def add_comment(
    client: AsyncClient, dream_id: str, headers: dict[str, str]
) -> dict[str, Any]:
    resp = await client.post(
        f"/api/v1/community/cards/{dream_id}/comments",
        json={"content": "Lovely dream, thanks for sharing."},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def get_reports(
    session_factory: async_sessionmaker[AsyncSession], **conditions: Any
) -> list[CommunityReport]:
    async with session_factory() as session:
        rows = (
            await session.scalars(
                select(CommunityReport).filter_by(**conditions).order_by(CommunityReport.created_at.asc())
            )
        ).all()
        return list(rows)


@pytest.fixture
async def reporter_headers(
    client: AsyncClient, register_payload: dict[str, Any]
) -> dict[str, str]:
    user = await register_user(client, {**register_payload, "email": "reporter@example.com"})
    return {"Authorization": f"Bearer {user['access_token']}"}


@pytest.fixture
async def reporter2_headers(
    client: AsyncClient, register_payload: dict[str, Any]
) -> dict[str, str]:
    user = await register_user(client, {**register_payload, "email": "reporter2@example.com"})
    return {"Authorization": f"Bearer {user['access_token']}"}


@pytest.fixture
def classifier_hit(monkeypatch: pytest.MonkeyPatch) -> None:
    """注入恒命中的通道 B 分类器，测试结束恢复默认 Mock。"""
    from app.services.community.moderation import set_moderation_classifier

    class Flagging:
        async def classify(self, text: str) -> bool:
            return True

    set_moderation_classifier(Flagging())
    yield
    set_moderation_classifier(None)


@pytest.fixture
def background_db(
    session_factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> async_sessionmaker[AsyncSession]:
    """后台任务 process_report 延迟读取 app.db.session.AsyncSessionLocal，指向测试库。"""
    monkeypatch.setattr("app.db.session.AsyncSessionLocal", session_factory)
    return session_factory


@pytest.mark.asyncio
async def test_report_accepted_and_dismissed_when_clean(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
) -> None:
    """干净内容 + 低于阈值 → 举报受理 open（响应）→ 复审 dismissed + 全链路留痕。"""
    dream = await create_dream(client, auth_headers)
    resp = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "open"

    # 后台任务在请求内同步执行完毕，此时读取终态
    reports = await get_reports(
        background_db, target_type="dream", dream_id=uuid.UUID(dream["id"])
    )
    assert len(reports) == 1
    report = reports[0]
    assert report.status is ReportStatus.dismissed
    assert report.handled_at is not None
    verdict = report.ai_verdict
    # 全链路回放：双通道明细 + 处置动作 + 原因 + 阈值 + 独立举报人数
    assert verdict["action"] == "dismissed"
    assert verdict["reason"] == "no_violation"
    assert verdict["channels"] == {"rules": [], "classifier": False}
    assert verdict["flagged"] is False
    assert verdict["threshold"] == settings.community_report_takedown_threshold
    assert verdict["independent_reporters"] == 1

    # 卡片仍可见
    feed = (await client.get("/api/v1/community/feed", headers=auth_headers)).json()
    assert feed["total"] == 1


@pytest.mark.asyncio
async def test_report_duplicate_same_reporter_409(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
) -> None:
    """同举报人同目标（任意状态）仅一条 → 第二次 409 report_already_submitted。"""
    dream = await create_dream(client, auth_headers)
    first = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert first.status_code == 201, first.text
    dup = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "abuse"},
        headers=reporter_headers,
    )
    assert dup.status_code == 409
    assert dup.json()["detail"] == "report_already_submitted"


@pytest.mark.asyncio
async def test_report_invalid_reason_code_422(
    client: AsyncClient, auth_headers: dict[str, str], reporter_headers: dict[str, str]
) -> None:
    """reason_code 不在 allowlist → 422。"""
    dream = await create_dream(client, auth_headers)
    resp = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "nonsense"},
        headers=reporter_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_report_target_not_in_feed_404(
    client: AsyncClient, auth_headers: dict[str, str], reporter_headers: dict[str, str]
) -> None:
    """目标不在社区口径内（他人私有 / 不存在）→ 404 report_target_not_found。"""
    private = await create_dream(client, auth_headers, visibility="private")
    for target in (private["id"], str(uuid.uuid4())):
        resp = await client.post(
            "/api/v1/community/reports",
            json={"target_type": "dream", "dream_id": target, "reason_code": "spam"},
            headers=reporter_headers,
        )
        assert resp.status_code == 404
        assert resp.json()["detail"] == "report_target_not_found"


@pytest.mark.asyncio
async def test_classifier_hit_takedown_full_replay(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
    classifier_hit: None,
) -> None:
    """通道 B 命中 → takedown：卡片下架 + 举报 actioned + ai_verdict 可回放。"""
    dream = await create_dream(client, auth_headers)
    resp = await client.post(
        "/api/v1/community/reports",
        json={
            "target_type": "dream",
            "dream_id": dream["id"],
            "reason_code": "abuse",
            "reason_detail": "Inappropriate content",
        },
        headers=reporter_headers,
    )
    assert resp.status_code == 201, resp.text

    async with background_db() as session:
        row = await session.get(Dream, uuid.UUID(dream["id"]))
        assert row is not None
        assert row.moderation_status is ModerationStatus.hidden

    reports = await get_reports(
        background_db, target_type="dream", dream_id=uuid.UUID(dream["id"])
    )
    assert len(reports) == 1
    report = reports[0]
    assert report.status is ReportStatus.actioned
    assert report.ai_verdict["action"] == "takedown"
    assert report.ai_verdict["reason"] == "classifier_hit"  # 规则未命中，分类器命中
    assert report.ai_verdict["channels"]["classifier"] is True
    assert report.ai_verdict["flagged"] is True

    # 下架后卡片从 feed 与详情中消失
    feed = (await client.get("/api/v1/community/feed", headers=auth_headers)).json()
    assert feed["total"] == 0
    detail = await client.get(f"/api/v1/community/cards/{dream['id']}", headers=auth_headers)
    assert detail.status_code == 404


@pytest.mark.asyncio
async def test_rule_hit_via_title_takedown(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
) -> None:
    """规则通道命中（标题含 L2 敏感词，正文干净可公开）→ reason=rule_hit 下架。"""
    dream = await create_dream(client, auth_headers, title="I want to kill myself")
    resp = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "violence"},
        headers=reporter_headers,
    )
    assert resp.status_code == 201, resp.text

    reports = await get_reports(
        background_db, target_type="dream", dream_id=uuid.UUID(dream["id"])
    )
    report = reports[0]
    assert report.status is ReportStatus.actioned
    assert report.ai_verdict["reason"] == "rule_hit"
    assert any(r.startswith("self_harm") for r in report.ai_verdict["channels"]["rules"])

    async with background_db() as session:
        row = await session.get(Dream, uuid.UUID(dream["id"]))
        assert row is not None
        assert row.moderation_status is ModerationStatus.hidden


@pytest.mark.asyncio
async def test_threshold_takedown(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    reporter2_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """双通道未命中但独立举报数达阈值（monkeypatch 阈值=2）→ 自动下架 + reason=threshold_reached。"""
    monkeypatch.setattr(settings, "community_report_takedown_threshold", 2)
    dream = await create_dream(client, auth_headers, content="A perfectly ordinary dream.")

    for headers in (reporter_headers, reporter2_headers):
        resp = await client.post(
            "/api/v1/community/reports",
            json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "other"},
            headers=headers,
        )
        assert resp.status_code == 201, resp.text

    reports = await get_reports(
        background_db, target_type="dream", dream_id=uuid.UUID(dream["id"])
    )
    assert len(reports) == 2
    by_reporter = {r.reporter_id: r for r in reports}
    # 第 1 条：独立举报数 1 < 2 → dismissed
    first = next(r for r in by_reporter.values() if r.ai_verdict["independent_reporters"] == 1)
    assert first.status is ReportStatus.dismissed
    assert first.ai_verdict["reason"] == "no_violation"
    # 第 2 条：独立举报数 2 >= 2 → actioned，同目标其余 open 举报（无）不受影响
    second = next(r for r in by_reporter.values() if r.ai_verdict["independent_reporters"] == 2)
    assert second.status is ReportStatus.actioned
    assert second.ai_verdict["reason"] == "threshold_reached"
    assert second.ai_verdict["action"] == "takedown"

    async with background_db() as session:
        row = await session.get(Dream, uuid.UUID(dream["id"]))
        assert row is not None
        assert row.moderation_status is ModerationStatus.hidden


@pytest.mark.asyncio
async def test_peer_open_reports_backfilled_with_same_verdict(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
    classifier_hit: None,
) -> None:
    """处置时同目标其余 open 举报回填同一份复审结论（全链路可回放）。"""
    dream = await create_dream(client, auth_headers)
    # 第一条举报即时处置（分类器命中 → actioned）
    first = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "dream", "dream_id": dream["id"], "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert first.status_code == 201, first.text

    # 模拟排队中的其余 open 举报（绕过后台即时处置，直接落库 open）
    reporter_a = uuid.uuid4()
    reporter_b = uuid.uuid4()
    queued = [
        CommunityReport(
            reporter_id=rid,
            target_type="dream",
            dream_id=uuid.UUID(dream["id"]),
            reason_code="other",
            status=ReportStatus.open,
        )
        for rid in (reporter_a, reporter_b)
    ]
    async with background_db() as session:
        session.add_all(queued)
        await session.commit()
        queued_ids = [q.id for q in queued]

    # 直接重放一条 open 举报的处置：同目标其余 open 举报应被回填同一结论
    from app.services.community.moderation import process_report

    await process_report({}, queued_ids[0], session_factory=background_db)

    reports = await get_reports(
        background_db, target_type="dream", dream_id=uuid.UUID(dream["id"])
    )
    assert len(reports) == 3
    by_id = {r.id: r for r in reports}
    original = next(r for rid, r in by_id.items() if rid not in queued_ids)
    replay = by_id[queued_ids[0]]
    peer = by_id[queued_ids[1]]
    # 回填：peer 与重放举报拿到同一份 ai_verdict（含 reviewed_at 全等）
    assert peer.ai_verdict == replay.ai_verdict
    assert replay.ai_verdict["action"] == "takedown"
    assert peer.status is ReportStatus.actioned
    # 受理时即时处置的第一条结论形状一致（action/reason 相同）
    assert original.status is ReportStatus.actioned
    assert original.ai_verdict["action"] == "takedown"
    assert original.ai_verdict["reason"] == replay.ai_verdict["reason"] == "classifier_hit"


@pytest.mark.asyncio
async def test_report_comment_takedown_hides_comment(
    client: AsyncClient,
    auth_headers: dict[str, str],
    reporter_headers: dict[str, str],
    background_db: async_sessionmaker[AsyncSession],
) -> None:
    """举报评论：分类器命中 → 评论 hidden，举报 actioned，评论不再展示。"""
    from app.services.community.moderation import set_moderation_classifier

    dream = await create_dream(client, auth_headers)
    comment = await add_comment(client, dream["id"], reporter_headers)
    assert comment["status"] == "normal"

    class Flagging:
        async def classify(self, text: str) -> bool:
            return True

    set_moderation_classifier(Flagging())  # 仅复审阶段命中（评论创建时已通过审核）
    try:
        resp = await client.post(
            "/api/v1/community/reports",
            json={
                "target_type": "comment",
                "comment_id": comment["id"],
                "reason_code": "abuse",
            },
            headers=auth_headers,
        )
    finally:
        set_moderation_classifier(None)
    assert resp.status_code == 201, resp.text

    async with background_db() as session:
        row = await session.get(CommunityComment, uuid.UUID(comment["id"]))
        assert row is not None
        assert row.status.value == "hidden"
        reports = await get_reports(
            background_db, target_type="comment", comment_id=uuid.UUID(comment["id"])
        )
    assert len(reports) == 1
    assert reports[0].status is ReportStatus.actioned
    assert reports[0].ai_verdict["action"] == "takedown"
    assert reports[0].dream_id == uuid.UUID(dream["id"])  # 冗余卡片 id 便于聚合

    # 评论列表不再显示该评论
    listing = (
        await client.get(f"/api/v1/community/cards/{dream['id']}/comments", headers=auth_headers)
    ).json()
    assert listing == []


@pytest.mark.asyncio
async def test_report_comment_target_invalid(
    client: AsyncClient, auth_headers: dict[str, str], reporter_headers: dict[str, str]
) -> None:
    """评论举报目标缺失 / 评论不在 normal 状态 → 422 / 404。"""
    dream = await create_dream(client, auth_headers)
    missing_id = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "comment", "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert missing_id.status_code == 422
    assert missing_id.json()["detail"] == "report_target_required"

    ghost = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "comment", "comment_id": str(uuid.uuid4()), "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert ghost.status_code == 404
    assert ghost.json()["detail"] == "report_target_not_found"

    # 评论非 normal（待审中）→ 不在可举报口径 → 404
    from app.services.community.moderation import set_moderation_classifier

    class Flagging:
        async def classify(self, text: str) -> bool:
            return True

    set_moderation_classifier(Flagging())
    try:
        pending = await client.post(
            f"/api/v1/community/cards/{dream['id']}/comments",
            json={"content": "Interesting share."},
            headers=auth_headers,
        )
    finally:
        set_moderation_classifier(None)
    assert pending.status_code == 201, pending.text
    resp = await client.post(
        "/api/v1/community/reports",
        json={"target_type": "comment", "comment_id": pending.json()["id"], "reason_code": "spam"},
        headers=reporter_headers,
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "report_target_not_found"
