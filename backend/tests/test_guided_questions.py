"""引导问题接口测试：AI 生成（mock provider）/ 参数校验 / 失败回退。"""

from typing import Any

import pytest
from httpx import AsyncClient

from app.services.llm.gateway import LlmGatewayError

URL = "/api/v1/questions/guided"

_VALID_BODY: dict[str, Any] = {
    "emotion_primary": "anxious",
    "emotion_intensity": 4,
    "keywords": ["ocean", "falling"],
}


@pytest.mark.asyncio
async def test_guided_questions_returns_ai_questions(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """mock provider 返回合法 payload → 200 且问题非空。"""
    resp = await client.post(URL, json=_VALID_BODY, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    questions = resp.json()["questions"]
    assert len(questions) >= 3
    assert all(isinstance(q, str) and q.strip() for q in questions)


@pytest.mark.asyncio
async def test_guided_questions_requires_auth(client: AsyncClient) -> None:
    """未登录 → 401。"""
    resp = await client.post(URL, json=_VALID_BODY)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_guided_questions_requires_keywords(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """关键词为空 → 422（无关键词由前端直接使用通用问题）。"""
    resp = await client.post(
        URL,
        json={"emotion_primary": "calm", "emotion_intensity": 3, "keywords": []},
        headers=auth_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_guided_questions_rejects_too_many_keywords(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """关键词超过 5 个 → 422。"""
    resp = await client.post(
        URL,
        json={"emotion_primary": "calm", "keywords": ["a", "b", "c", "d", "e", "f"]},
        headers=auth_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_guided_questions_rejects_unknown_emotion(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    """非枚举情绪 → 422。"""
    resp = await client.post(
        URL,
        json={"emotion_primary": "ecstatic", "keywords": ["ocean"]},
        headers=auth_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_guided_questions_llm_failure_falls_back(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """网关耗尽 → 200 + 空列表（前端回退通用问题）。"""

    async def fake_call(db: Any, **kwargs: Any) -> Any:
        assert kwargs["task"] == "guided_questions"
        assert kwargs["tier"] == "small"
        raise LlmGatewayError("gateway exhausted")

    monkeypatch.setattr("app.services.llm.gateway.call_llm", fake_call)
    resp = await client.post(URL, json=_VALID_BODY, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["questions"] == []
