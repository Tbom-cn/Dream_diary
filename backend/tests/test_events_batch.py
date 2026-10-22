"""事件埋点批量上报：allowlist 拒绝、1 秒去重、匿名/登录态。"""

from datetime import UTC, datetime

from conftest import anon_id, register_user
from httpx import AsyncClient


def evt(name: str, anonymous_id: str | None = None, occurred_at: str | None = None) -> dict:
    body: dict = {"event": name}
    if anonymous_id:
        body["anonymous_id"] = anonymous_id
    if occurred_at:
        body["occurred_at"] = occurred_at
    return body


async def test_batch_accepts_dictionary_events(client: AsyncClient) -> None:
    """字典内事件（匿名）→ 202 accepted 计数。"""
    aid = anon_id()
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("record_start", aid), evt("community_view", aid)]},
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 2, "duplicated": 0, "rejected": 0}


async def test_batch_rejects_unknown_event_names(client: AsyncClient) -> None:
    """字典外事件名 → rejected 计数，不影响批内其他事件。"""
    aid = anon_id()
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("made_up_event", aid), evt("record_start", aid)]},
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 1, "duplicated": 0, "rejected": 1}


async def test_batch_dedupes_within_one_second(client: AsyncClient) -> None:
    """同 identity + 同事件 + 同秒 occurred_at → 第二条 duplicated。"""
    aid = anon_id()
    occurred = "2026-01-15T10:30:00Z"
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("record_start", aid, occurred), evt("record_start", aid, occurred)]},
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 1, "duplicated": 1, "rejected": 0}


async def test_batch_dedup_window_is_one_second(client: AsyncClient) -> None:
    """occurred_at 相差 ≥ 1 秒 → 两条都接受。"""
    aid = anon_id()
    t1 = "2026-01-15T10:30:00Z"
    t2 = "2026-01-15T10:30:01Z"
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("record_start", aid, t1), evt("record_start", aid, t2)]},
    )
    assert resp.json() == {"accepted": 2, "duplicated": 0, "rejected": 0}


async def test_batch_different_anonymous_ids_not_deduped(client: AsyncClient) -> None:
    """不同匿名身份的同秒事件互不去重。"""
    occurred = "2026-01-15T10:30:00Z"
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("record_start", anon_id(), occurred), evt("record_start", anon_id(), occurred)]},
    )
    assert resp.json() == {"accepted": 2, "duplicated": 0, "rejected": 0}


async def test_batch_with_auth_token_binds_user(client: AsyncClient, register_payload: dict) -> None:
    """登录态上报：有效 access token → 事件计入 accepted；无效 token → 401。"""
    data = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("analysis_request", None, "2026-01-15T10:00:00Z")]},
        headers=headers,
    )
    assert resp.status_code == 202
    assert resp.json()["accepted"] == 1

    bad = await client.post(
        "/api/v1/events/batch",
        json={"events": [evt("analysis_request", None, "2026-01-15T10:00:00Z")]},
        headers={"Authorization": "Bearer garbage"},
    )
    assert bad.status_code == 401


async def test_batch_with_props_and_timezone_offset(client: AsyncClient) -> None:
    """带 props 与非 UTC 时区偏移时间 → 归一化接受。"""
    aid = anon_id()
    # +08:00 偏移（等同 02:00Z）
    occurred = "2026-01-15T10:00:00+08:00"
    resp = await client.post(
        "/api/v1/events/batch",
        json={"events": [{**evt("record_start", aid, occurred), "props": {"entry": "manual"}}]},
    )
    assert resp.json()["accepted"] == 1


async def test_batch_rejects_more_than_50_events(client: AsyncClient) -> None:
    """单批 > 50 条 → 422。"""
    aid = anon_id()
    occurred = datetime.now(UTC).isoformat()
    events = [evt("record_start", aid, occurred) for _ in range(51)]
    resp = await client.post("/api/v1/events/batch", json={"events": events})
    assert resp.status_code == 422


async def test_batch_accepts_empty_list(client: AsyncClient) -> None:
    """空批次 → 202 全零计数。"""
    resp = await client.post("/api/v1/events/batch", json={"events": []})
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 0, "duplicated": 0, "rejected": 0}
