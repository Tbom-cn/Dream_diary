"""引导问题路由：记录向导第 3 步依据所选情绪 + 关键词生成个性化引导问题。

- 需登录（消耗 LLM 配额并做用户级限流）；
- language 内容语言：query → users.language → DEFAULT_LANGUAGE；
- LLM 不可用（含限流）时返回空列表，前端回退通用问题（不阻断记录流程）。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.language import normalize_language
from app.db.session import get_db
from app.models import User
from app.routers.auth import get_current_user
from app.schemas.question import GuidedQuestionsIn, GuidedQuestionsOut
from app.services.guided_questions import generate_guided_questions

router = APIRouter(prefix="/api/v1/questions", tags=["questions"])


@router.post("/guided", response_model=GuidedQuestionsOut)
async def create_guided_questions(
    payload: GuidedQuestionsIn,
    language: str | None = Query(default=None, description="内容语言（如 en-US / zh-CN / ja-JP）"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GuidedQuestionsOut:
    """依据情绪 + 关键词生成引导问题；无关键词请由前端直接使用通用问题。"""
    questions = await generate_guided_questions(
        db,
        emotion_primary=payload.emotion_primary.value,
        emotion_intensity=payload.emotion_intensity,
        keywords=payload.keywords,
        language=normalize_language(language or current_user.language),
        user_id=current_user.id,
    )
    return GuidedQuestionsOut(questions=questions)
