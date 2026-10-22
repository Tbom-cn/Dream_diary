"""语音转写路由（里程碑 4，文档「六、4」：multipart 上传 + 类型/大小/时长约束）。

- 仅接受 audio/* 类型，单文件 ≤15MB，时长 1-300 秒；
- 音频字节即读即弃（默认保留 0 天）；
- 引擎按 asr_provider 配置分发（mock / openai_compatible / volcengine），调用失败 502。
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.core.config import settings
from app.models.user import User
from app.routers.auth import get_current_user
from app.schemas.asr import TranscribeOut
from app.services.asr import AsrError, transcribe_audio

router = APIRouter(prefix="/api/v1/asr", tags=["asr"])

MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15MB
MIN_DURATION_SEC = 1.0
MAX_DURATION_SEC = 300.0


@router.post("/transcribe", response_model=TranscribeOut)
async def transcribe(
    file: UploadFile = File(...),
    duration_sec: float = Form(...),
    current_user: User = Depends(get_current_user),
) -> TranscribeOut:
    """上传录音并返回转写文本（需登录）。"""
    if not settings.asr_enabled:
        raise HTTPException(status_code=503, detail="asr_disabled")
    content_type = file.content_type or ""
    if not content_type.startswith("audio/"):
        raise HTTPException(status_code=422, detail="invalid_audio_type")

    audio = await file.read()
    if not audio:
        raise HTTPException(status_code=422, detail="empty_audio_file")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="audio_too_large")
    if duration_sec < MIN_DURATION_SEC or duration_sec > MAX_DURATION_SEC:
        raise HTTPException(status_code=422, detail="invalid_audio_duration")

    try:
        transcript = await transcribe_audio(audio, content_type, duration_sec)
    except AsrError:
        raise HTTPException(status_code=502, detail="asr_unavailable") from None
    return TranscribeOut(transcript=transcript, provider=settings.asr_provider)
