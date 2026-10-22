"""SPA fallback 路由（后端兜底）：深链接回退 index.html，后端前缀保持原生 404。

不依赖 frontend/dist（CI 可能未构建前端），用 tmp_path 构造最小站点，
仅验证 app.main.SPAStaticFiles 的兜底行为。
"""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.main import BACKEND_PATH_PREFIXES, SPAStaticFiles

INDEX_HTML = "<!doctype html><div id=root>dream-diary-spa</div>"


@pytest.fixture
def spa_app(tmp_path: Path) -> FastAPI:
    """最小 SPA 站点：仅 index.html 与一个静态资源。"""
    (tmp_path / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log('hi')", encoding="utf-8")

    spa = FastAPI()
    spa.mount(
        "/",
        SPAStaticFiles(directory=tmp_path, html=True, backend_prefixes=BACKEND_PATH_PREFIXES),
        name="frontend",
    )
    return spa


@pytest.fixture
async def spa_client(spa_app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=spa_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_root_serves_index(spa_client: AsyncClient) -> None:
    resp = await spa_client.get("/")
    assert resp.status_code == 200
    assert "dream-diary-spa" in resp.text


async def test_static_asset_served(spa_client: AsyncClient) -> None:
    resp = await spa_client.get("/assets/app.js")
    assert resp.status_code == 200
    assert "console.log" in resp.text


@pytest.mark.parametrize("path", ["/dreams", "/login", "/dreams/123/edit", "/settings/profile"])
async def test_deep_link_falls_back_to_index(spa_client: AsyncClient, path: str) -> None:
    resp = await spa_client.get(path)
    assert resp.status_code == 200
    assert "dream-diary-spa" in resp.text


@pytest.mark.parametrize("path", ["/api/v1/unknown", "/admin/unknown", "/verify-email/unknown"])
async def test_backend_prefix_not_fallback(spa_client: AsyncClient, path: str) -> None:
    resp = await spa_client.get(path)
    assert resp.status_code == 404
