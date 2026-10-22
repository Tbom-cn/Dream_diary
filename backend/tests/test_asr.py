"""语音转写接口测试（POST /api/v1/asr/transcribe）：约束与 Mock 契约。"""

from typing import ClassVar, Self

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.services import asr as asr_module

MAX_AUDIO_BYTES = 15 * 1024 * 1024


def transcribe_files(content: bytes, mime: str = "audio/webm"):
    """构造 multipart 上载体。"""
    return {"file": ("voice.webm", content, mime)}


@pytest.mark.asyncio
async def test_transcribe_success(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """合法上传返回 200：固定样例转写 + mock provider。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"fake-audio-bytes"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["transcript"]
    assert body["provider"] == "mock"


@pytest.mark.asyncio
async def test_transcribe_disabled(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ASR_ENABLED=false → 503 asr_disabled（不进入转写流程）。"""
    monkeypatch.setattr(settings, "asr_enabled", False)
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"fake-audio-bytes"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 503
    assert resp.json()["detail"] == "asr_disabled"


@pytest.mark.asyncio
async def test_transcribe_unauthorized(client: AsyncClient) -> None:
    """未登录 → 401。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"x"),
        data={"duration_sec": "10"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_transcribe_invalid_type(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """非 audio/* 类型 → 422 invalid_audio_type。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files={"file": ("note.txt", b"hello", "text/plain")},
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "invalid_audio_type"


@pytest.mark.asyncio
async def test_transcribe_empty_file(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """空文件 → 422 empty_audio_file。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b""),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "empty_audio_file"


@pytest.mark.asyncio
async def test_transcribe_too_large(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """超过 15MB → 413 audio_too_large。"""
    big = b"x" * (MAX_AUDIO_BYTES + 1)
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(big),
        data={"duration_sec": "60"},
        headers=auth_headers,
    )
    assert resp.status_code == 413
    assert resp.json()["detail"] == "audio_too_large"


@pytest.mark.asyncio
@pytest.mark.parametrize("duration", ["0", "0.5", "300.5", "1000"])
async def test_transcribe_invalid_duration(
    client: AsyncClient, auth_headers: dict[str, str], duration: str
) -> None:
    """时长越界（<1 或 >300）→ 422 invalid_audio_duration。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"audio"),
        data={"duration_sec": duration},
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "invalid_audio_duration"


@pytest.mark.asyncio
async def test_transcribe_missing_duration(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    """缺 duration_sec 表单字段 → 422。"""
    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"audio"),
        headers=auth_headers,
    )
    assert resp.status_code == 422


class _FakeResponse:
    """模拟 httpx.Response（仅覆盖被测代码用到的字段）。"""

    def __init__(self, status_code: int = 200, headers: dict[str, str] | None = None, json_body=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._json = json_body
        self.text = ""

    def json(self):
        if self._json is None:
            raise ValueError("no json body")
        return self._json


class _FakeAsyncClient:
    """替换 httpx.AsyncClient：记录最近一次请求，返回预置响应。"""

    response: _FakeResponse | None = None
    last_request: ClassVar[dict] = {}

    def __init__(self, *args, **kwargs) -> None:
        pass

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args) -> bool:
        return False

    async def post(self, url: str, **kwargs) -> _FakeResponse:
        _FakeAsyncClient.last_request = {"url": url, **kwargs}
        assert _FakeAsyncClient.response is not None
        return _FakeAsyncClient.response


def _use_fake_httpx(monkeypatch: pytest.MonkeyPatch, response: _FakeResponse) -> None:
    """让 services.asr 内的 httpx.AsyncClient 指向假客户端。"""
    _FakeAsyncClient.response = response
    _FakeAsyncClient.last_request = {}
    monkeypatch.setattr(asr_module.httpx, "AsyncClient", _FakeAsyncClient)


@pytest.mark.asyncio
async def test_transcribe_volcengine_success(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """volcengine provider：WAV 上传，头部状态码 20000000，取 result.text。"""
    monkeypatch.setattr(settings, "asr_provider", "volcengine")
    monkeypatch.setattr(settings, "asr_volc_api_key", "sk-test")
    monkeypatch.setattr(settings, "asr_volc_language", "zh-CN")
    _use_fake_httpx(
        monkeypatch,
        _FakeResponse(
            headers={"X-Api-Status-Code": "20000000", "X-Api-Message": "OK"},
            json_body={"result": {"text": "  我做了一个飞翔的梦  "}},
        ),
    )

    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"RIFFfake", mime="audio/wav"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["transcript"] == "我做了一个飞翔的梦"
    assert body["provider"] == "volcengine"

    sent = _FakeAsyncClient.last_request
    assert sent["url"].endswith("/api/v3/auc/bigmodel/recognize/flash")
    assert sent["headers"]["X-Api-Key"] == "sk-test"
    assert sent["headers"]["X-Api-Resource-Id"] == settings.asr_volc_resource_id
    assert sent["json"]["audio"]["format"] == "wav"
    assert sent["json"]["audio"]["language"] == "zh-CN"


@pytest.mark.asyncio
async def test_transcribe_volcengine_legacy_auth(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """未配新版 API Key 时回退旧版控制台鉴权（App-Key + Access-Key）。"""
    monkeypatch.setattr(settings, "asr_provider", "volcengine")
    monkeypatch.setattr(settings, "asr_volc_api_key", "")
    monkeypatch.setattr(settings, "asr_volc_app_key", "app-123")
    monkeypatch.setattr(settings, "asr_volc_access_key", "access-456")
    _use_fake_httpx(
        monkeypatch,
        _FakeResponse(
            headers={"X-Api-Status-Code": "20000000"},
            json_body={"result": {"text": "hello"}},
        ),
    )

    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"ID3fake", mime="audio/mpeg"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 200, resp.text
    sent = _FakeAsyncClient.last_request
    assert sent["headers"]["X-Api-App-Key"] == "app-123"
    assert sent["headers"]["X-Api-Access-Key"] == "access-456"
    assert "X-Api-Key" not in sent["headers"]
    assert sent["json"]["audio"]["format"] == "mp3"


@pytest.mark.asyncio
async def test_transcribe_volcengine_engine_error(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """引擎业务错误（状态码非 20000000）→ 502 asr_unavailable。"""
    monkeypatch.setattr(settings, "asr_provider", "volcengine")
    monkeypatch.setattr(settings, "asr_volc_api_key", "sk-test")
    _use_fake_httpx(
        monkeypatch,
        _FakeResponse(
            headers={"X-Api-Status-Code": "45000001", "X-Api-Message": "invalid param"},
            json_body={"result": {"text": ""}},
        ),
    )

    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"RIFFfake", mime="audio/wav"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 502
    assert resp.json()["detail"] == "asr_unavailable"


@pytest.mark.asyncio
async def test_transcribe_volcengine_unsupported_webm(
    client: AsyncClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """webm 不被极速版支持 → 502（前端须改录 WAV）。"""
    monkeypatch.setattr(settings, "asr_provider", "volcengine")
    monkeypatch.setattr(settings, "asr_volc_api_key", "sk-test")

    resp = await client.post(
        "/api/v1/asr/transcribe",
        files=transcribe_files(b"webm-bytes", mime="audio/webm;codecs=opus"),
        data={"duration_sec": "10"},
        headers=auth_headers,
    )
    assert resp.status_code == 502
    assert resp.json()["detail"] == "asr_unavailable"
