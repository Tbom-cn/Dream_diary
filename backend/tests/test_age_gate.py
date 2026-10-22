"""年龄门槛：未满 18 / 未来年份一律 422 age_gate_failed，满 18 通过。"""

from typing import Any

from conftest import register_user
from httpx import AsyncClient


async def test_register_rejects_under_18(client: AsyncClient, register_payload: dict, current_year: int) -> None:
    """17 岁 → 422 age_gate_failed。"""
    payload = {**register_payload, "birth_year": current_year - 17}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "age_gate_failed"


async def test_register_rejects_future_birth_year(client: AsyncClient, register_payload: dict, current_year: int) -> None:
    """未来年份视为未满 18 → 422。"""
    payload = {**register_payload, "birth_year": current_year + 1}
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "age_gate_failed"


async def test_register_accepts_exactly_18(client: AsyncClient, register_payload: dict, current_year: int) -> None:
    """恰好 18 岁（按年份差）→ 通过并落 age_gate_pass 埋点。"""
    payload: dict[str, Any] = {**register_payload, "birth_year": current_year - 18}
    data = await register_user(client, payload)
    assert data["status"] == "active"


async def test_register_accepts_senior(client: AsyncClient, register_payload: dict, current_year: int) -> None:
    """年长用户正常通过。"""
    payload = {**register_payload, "birth_year": current_year - 80}
    data = await register_user(client, payload)
    assert data["status"] == "active"
