"""情绪热力图测试（验收标准：分享率可被观测之外的观察面板）。

覆盖：未登录 401 / 空数据 days=[] 与窗口边界 / 按用户时区自然日归桶
（本地 22:00 → UTC 次日仍归本地日，不泄漏到"今天"桶）/ count/avg/max/
dominant 聚合 / 只统计本人未删除梦境 / 下钻当日梦境列表 / months 参数校验。

时间构造说明：一律用相对日期（now(tz) 往回推），避免跨日运行时日期漂移；
DST 由 ZoneInfo astimezone 自动处理（EDT/EST 均成立）。
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from httpx import AsyncClient

from tests.conftest import register_user

TZ = ZoneInfo("America/New_York")


def occurred_at_iso(local_date, hour: int) -> str:
    """用户本地日时刻 → naive UTC ISO 字符串（POST /dreams 的 occurred_at）。"""
    local = datetime(local_date.year, local_date.month, local_date.day, hour, tzinfo=TZ)
    return local.astimezone(UTC).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%SZ")


async def create_dream(
    client: AsyncClient, headers: dict[str, str], occurred_at: str, **overrides: Any
):
    """创建一条指定发生时间的梦境，返回响应 JSON。"""
    payload = {
        "content": overrides.pop("content", "I was walking through a quiet forest."),
        "emotion_primary": overrides.pop("emotion_primary", "calm"),
        "emotion_intensity": overrides.pop("emotion_intensity", 3),
        "tags": overrides.pop("tags", []),
        "source": overrides.pop("source", "manual"),
        "occurred_at": occurred_at,
        **overrides,
    }
    resp = await client.post("/api/v1/dreams", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_heatmap_requires_auth(client: AsyncClient):
    resp = await client.get("/api/v1/stats/emotion-heatmap")
    assert resp.status_code == 401


async def test_heatmap_empty_window(
    client: AsyncClient, register_payload: dict[str, Any]
):
    """无梦境：days 为空；窗口为用户时区近 3 个月（months 默认 3 → 90 天）。"""
    user = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    resp = await client.get("/api/v1/stats/emotion-heatmap", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["timezone"] == "America/New_York"
    assert body["days"] == []

    expected_end = datetime.now(TZ).date()
    expected_start = expected_end - timedelta(days=90)
    assert body["end_date"] == expected_end.isoformat()
    assert body["start_date"] == expected_start.isoformat()


async def test_heatmap_buckets_by_user_timezone(
    client: AsyncClient, register_payload: dict[str, Any]
):
    """跨时区归桶：本地 22:00（→ UTC 次日）仍归本地日，不泄漏到"今天"桶。"""
    user = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    today_local = datetime.now(TZ).date()
    yesterday = today_local - timedelta(days=1)
    two_days_ago = today_local - timedelta(days=2)

    # 同一本地日两条（22:00 / 23:30 → 均落在 UTC 次日凌晨）
    d1 = await create_dream(
        client,
        headers,
        occurred_at_iso(yesterday, 22),
        title="Night flight",
        emotion_primary="calm",
        emotion_intensity=3,
        tags=["flying"],
    )
    d2 = await create_dream(
        client,
        headers,
        occurred_at_iso(yesterday, 23),
        emotion_primary="calm",
        emotion_intensity=5,
        tags=["flying"],
    )
    # 更早一日一条
    await create_dream(
        client,
        headers,
        occurred_at_iso(two_days_ago, 10),
        emotion_primary="anxious",
        emotion_intensity=1,
        tags=["exam"],
    )

    resp = await client.get("/api/v1/stats/emotion-heatmap?months=3", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    days = {d["date"]: d for d in body["days"]}
    assert len(body["days"]) == 2

    b_yesterday = days[yesterday.isoformat()]
    assert b_yesterday["count"] == 2
    assert b_yesterday["avg_intensity"] == 4.0
    assert b_yesterday["max_intensity"] == 5
    assert b_yesterday["dominant_emotion"] == "calm"

    b_older = days[two_days_ago.isoformat()]
    assert b_older["count"] == 1
    assert b_older["avg_intensity"] == 1.0
    assert b_older["max_intensity"] == 1
    assert b_older["dominant_emotion"] == "anxious"

    # 时区边界：本地昨夜 22:00 的 UTC 日期即"今天"，
    # 今天没有本地梦境 → 今天不得成桶（否则说明按 UTC 归桶了）
    assert today_local.isoformat() not in days

    # d1/d2 出现在下钻接口的当日列表中
    detail = await client.get(
        f"/api/v1/stats/heatmap/{yesterday.isoformat()}", headers=headers
    )
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["date"] == yesterday.isoformat()
    assert detail_body["total"] == 2
    assert {item["id"] for item in detail_body["dreams"]} == {d1["id"], d2["id"]}


async def test_heatmap_excludes_others_and_deleted(
    client: AsyncClient, register_payload: dict[str, Any]
):
    """只统计本人未删除梦境：他人梦境不计入；软删除后从热力图消失。"""
    user_a = await register_user(
        client, {**register_payload, "email": "a@example.com"}
    )
    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    user_b = await register_user(
        client, {**register_payload, "email": "b@example.com"}
    )
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    today_local = datetime.now(TZ).date()
    yesterday = today_local - timedelta(days=1)

    mine = await create_dream(client, headers_a, occurred_at_iso(yesterday, 21))
    await create_dream(client, headers_b, occurred_at_iso(yesterday, 22))

    resp = await client.get("/api/v1/stats/emotion-heatmap", headers=headers_a)
    days = {d["date"]: d for d in resp.json()["days"]}
    assert len(days) == 1
    assert days[yesterday.isoformat()]["count"] == 1

    # 软删除后热力图为空
    resp = await client.delete(f"/api/v1/dreams/{mine['id']}", headers=headers_a)
    assert resp.status_code == 204
    resp = await client.get("/api/v1/stats/emotion-heatmap", headers=headers_a)
    assert resp.json()["days"] == []


async def test_heatmap_day_detail_empty_day(client: AsyncClient, register_payload: dict[str, Any]):
    """下钻无梦境日期：total=0 且 dreams 为空。"""
    user = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    quiet_day = datetime.now(TZ).date() - timedelta(days=10)
    resp = await client.get(
        f"/api/v1/stats/heatmap/{quiet_day.isoformat()}", headers=headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["date"] == quiet_day.isoformat()
    assert body["total"] == 0
    assert body["dreams"] == []


async def test_heatmap_months_validation(client: AsyncClient, register_payload: dict[str, Any]):
    """months 越界 422；合法边界（1 / 12）通过。"""
    user = await register_user(client, register_payload)
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    for months in ("0", "13"):
        resp = await client.get(
            f"/api/v1/stats/emotion-heatmap?months={months}", headers=headers
        )
        assert resp.status_code == 422

    for months in ("1", "12"):
        resp = await client.get(
            f"/api/v1/stats/emotion-heatmap?months={months}", headers=headers
        )
        assert resp.status_code == 200
