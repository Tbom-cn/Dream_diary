"""语音转写服务（文档「六、4」ASR 约束）。

- provider=mock（dev 默认）：不调用外部引擎，返回固定样例转写（可命中多个
  预置标签，便于演示链路）；
- provider=openai_compatible：POST {asr_base_url}/audio/transcriptions（multipart，
  Bearer 鉴权，model/response_format=json），兼容 OpenAI Whisper 及同构网关；
- provider=volcengine：POST 火山引擎豆包「录音文件识别极速版 flash」，
  音频 base64 内联（audio.data），同步返回 result.text；
- 音频字节即读即弃（默认保留 0 天，不落盘不落库）；
- 失败统一抛 AsrError，由路由层映射为 502 asr_unavailable。
"""

import base64
import logging
import uuid

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class AsrError(RuntimeError):
    """转写引擎不可用 / 调用失败（路由层映射 502 asr_unavailable）。"""


# 固定样例转写：刻意包含 flying / ocean / snake / weightless 等预置标签词
MOCK_TRANSCRIPT = (
    "I was flying over a dark ocean under a strange sky, and a huge snake was "
    "chasing me. I felt weightless and anxious, and then everything turned lucid."
)


async def transcribe_audio(audio: bytes, content_type: str, duration_sec: float) -> str:
    """按 asr_provider 分发转写；仅记录元数据日志（不含音频本体）。"""
    if settings.asr_provider == "openai_compatible":
        return await _transcribe_openai_compatible(audio, content_type)
    if settings.asr_provider == "volcengine":
        return await _transcribe_volcengine(audio, content_type)
    logger.info(
        "asr(mock): %d bytes, type=%s, duration=%.1fs; audio discarded immediately",
        len(audio),
        content_type,
        duration_sec,
    )
    return MOCK_TRANSCRIPT


async def _transcribe_openai_compatible(audio: bytes, content_type: str) -> str:
    """OpenAI 兼容转写：multipart 上传，response_format=json 取 text 字段。"""
    url = f"{settings.asr_base_url.rstrip('/')}/audio/transcriptions"
    try:
        async with httpx.AsyncClient(timeout=settings.asr_timeout_seconds) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.asr_api_key}"},
                files={
                    "file": ("audio", audio, content_type or "application/octet-stream")
                },
                data={"model": settings.asr_model, "response_format": "json"},
            )
    except httpx.HTTPError:
        logger.exception("asr(openai_compatible): request failed")
        raise AsrError("asr_request_failed") from None

    if response.status_code >= 400:
        logger.error(
            "asr(openai_compatible): http %d: %s", response.status_code, response.text[:200]
        )
        raise AsrError("asr_http_error")

    try:
        text = str(response.json()["text"]).strip()
    except (ValueError, KeyError):
        logger.error("asr(openai_compatible): unexpected response body")
        raise AsrError("asr_invalid_response") from None
    if not text:
        raise AsrError("asr_empty_transcript")
    logger.info("asr(openai_compatible): %d bytes transcribed; audio discarded immediately", len(audio))
    return text


# content_type → 极速版支持的容器格式（codec）。webm 不被支持，需前端改录 WAV。
_VOLC_AUDIO_FORMATS: dict[str, tuple[str, str]] = {
    "audio/wav": ("wav", "raw"),
    "audio/x-wav": ("wav", "raw"),
    "audio/wave": ("wav", "raw"),
    "audio/vnd.wave": ("wav", "raw"),
    "audio/mpeg": ("mp3", "raw"),
    "audio/mp3": ("mp3", "raw"),
    "audio/ogg": ("ogg", "opus"),
}


async def _transcribe_volcengine(audio: bytes, content_type: str) -> str:
    """火山引擎极速版 flash：base64 内联音频，同步返回 result.text。

    鉴权二选一：新版控制台 X-Api-Key；旧版控制台 X-Api-App-Key + X-Api-Access-Key。
    成功判定以响应头 X-Api-Status-Code == 20000000 为准（HTTP 层恒为 200）。
    """
    normalized = (content_type or "").split(";")[0].strip().lower()
    mapped = _VOLC_AUDIO_FORMATS.get(normalized)
    if mapped is None:
        logger.error("asr(volcengine): unsupported content_type=%s", content_type)
        raise AsrError("asr_unsupported_format")
    audio_format, codec = mapped

    headers = {
        "Content-Type": "application/json",
        "X-Api-Resource-Id": settings.asr_volc_resource_id,
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
    if settings.asr_volc_api_key:
        headers["X-Api-Key"] = settings.asr_volc_api_key
    else:
        headers["X-Api-App-Key"] = settings.asr_volc_app_key
        headers["X-Api-Access-Key"] = settings.asr_volc_access_key

    audio_payload: dict[str, str] = {
        "data": base64.b64encode(audio).decode("ascii"),
        "format": audio_format,
        "codec": codec,
    }
    if settings.asr_volc_language:
        audio_payload["language"] = settings.asr_volc_language
    payload = {
        "user": {"uid": "dream_diary"},
        "audio": audio_payload,
        "request": {"model_name": "bigmodel", "enable_punc": True, "enable_itn": True},
    }

    url = f"{settings.asr_volc_base_url.rstrip('/')}/api/v3/auc/bigmodel/recognize/flash"
    try:
        async with httpx.AsyncClient(timeout=settings.asr_timeout_seconds) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError:
        logger.exception("asr(volcengine): request failed")
        raise AsrError("asr_request_failed") from None

    if response.status_code >= 400:
        logger.error(
            "asr(volcengine): http %d: %s", response.status_code, response.text[:200]
        )
        raise AsrError("asr_http_error")

    status_code = response.headers.get("X-Api-Status-Code", "")
    if status_code != "20000000":
        logger.error(
            "asr(volcengine): status=%s message=%s",
            status_code,
            response.headers.get("X-Api-Message", ""),
        )
        raise AsrError("asr_engine_error")

    try:
        text = str(response.json()["result"]["text"]).strip()
    except (ValueError, KeyError, TypeError):
        logger.error("asr(volcengine): unexpected response body")
        raise AsrError("asr_invalid_response") from None
    if not text:
        raise AsrError("asr_empty_transcript")
    logger.info("asr(volcengine): %d bytes transcribed; audio discarded immediately", len(audio))
    return text
