"""引导问题服务（记录向导第 3 步）：依据所选情绪 + 关键词生成个性化引导问题。

- 经网关 small 档生成（结构化输出 _QuestionsOut），temperature 取结构化档配置；
- 用户只选情绪、无关键词时前端直接用通用问题，不调用本服务；
- 网关候选链耗尽（含限流）→ 返回空列表，前端回退通用问题，不阻断记录流程；
- 记账沿用请求会话，失败也 commit 保留失败账本行（全量留痕）。
"""

import logging
from string import Template

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.language import DEFAULT_LANGUAGE, language_name

logger = logging.getLogger(__name__)

PROMPT_VERSION = "guided-q-v1"

# 单次生成的问题条数上限（前端亦按此截断展示）
MAX_QUESTIONS = 4

_SYSTEM_PROMPT = """You are the guiding-question generator of a dream journal app.

The user is about to describe a dream. You are given the emotion the dream left \
them with and a few keywords (symbols) from the dream. Produce 3 to 4 short, \
specific, open-ended questions that help them recall and describe that dream in \
more detail.

You must answer with ONE json object only: no markdown fences, no commentary, and \
no text outside the json.
Example json output (shape only; content is illustrative):
{"questions": ["What was happening right before the fall?", "Who else was there?", "How did the dream end?"]}

Hard rules:
1. Output only the json object. Provide 3 to 4 questions.
2. Ground every question in the given emotion and keywords; never invent symbols the user did not mention.
3. Keep each question under 120 characters.
4. Write every question in $language_name. Keep the json key in English.
5. Keep the questions gentle, concrete, and non-judgmental; do not ask for private identifiers.
"""


class _QuestionsOut(BaseModel):
    """LLM 引导问题 Schema：网关按此校验，格式不符触发 schema_failed 重试。"""

    questions: list[str] = Field(default_factory=list)


def build_messages(
    *,
    emotion_primary: str,
    emotion_intensity: int,
    keywords: list[str],
    language: str = DEFAULT_LANGUAGE,
) -> list[dict[str, str]]:
    """构造引导问题调用消息；用户输入只进 user message。"""
    parts: list[str] = [f"Reported emotion: {emotion_primary} (intensity {emotion_intensity}/5)"]
    parts.append("Keywords from the dream: " + (", ".join(keywords) if keywords else "(none)"))
    parts.append("Produce the JSON object now.")
    return [
        {
            "role": "system",
            "content": Template(_SYSTEM_PROMPT).substitute(language_name=language_name(language)),
        },
        {"role": "user", "content": "\n".join(parts)},
    ]


async def generate_guided_questions(
    session: AsyncSession,
    *,
    emotion_primary: str,
    emotion_intensity: int,
    keywords: list[str],
    language: str,
    user_id,
) -> list[str]:
    """生成引导问题；网关失败（含限流/结构化输出失败）返回空列表走前端通用兜底。"""
    from app.services.llm.gateway import LlmGatewayError, call_llm

    try:
        result = await call_llm(
            session,
            task="guided_questions",
            tier="small",
            temperature=settings.llm_temperature_structured,
            messages=build_messages(
                emotion_primary=emotion_primary,
                emotion_intensity=emotion_intensity,
                keywords=keywords,
                language=language,
            ),
            prompt_version=PROMPT_VERSION,
            schema=_QuestionsOut,
            user_id=user_id,
        )
    except LlmGatewayError:
        logger.exception("generate_guided_questions: llm failed, falling back to generic")
        await session.commit()  # 保留失败账本行
        return []

    questions = [q.strip() for q in result.data.questions if q.strip()]
    await session.commit()  # 持久化本次调用账本行
    return questions[:MAX_QUESTIONS]
