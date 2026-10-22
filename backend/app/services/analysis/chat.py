"""多轮追问服务（文档「三、1」「二」）：解读页追问，SSE 流式回复。

安全处理（文档「九」）：
- 用户问题的 L2 安全拦截与限流预检由端点完成（需要 HTTP 状态码语义）；
- 回复流结束后做目标语言复查（check_language）：语言不一致 → SSE 下发
  {"type":"replace"} 安全话术，assistant 消息落库 safety_flag 标记；
- 温度取 settings.llm_temperature_chat（0.7），tier=small，候选链重试/降级/
  记账/用户级限流由网关承担（stream_llm）。

prompt 构造约束（文档「四、3」）：用户问题只进 user message，解读上下文进 system；
输出语言由 language 参数（内容语言）注入。
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.language import DEFAULT_LANGUAGE, language_name
from app.models import AnalysisMessage
from app.services.analysis.validator import check_language
from app.services.llm.gateway import stream_llm

PROMPT_VERSION = "fu-v3"

# 单条追问长度上限（端点校验）
QUESTION_MAX_CHARS = 500
# 携带的最近对话条数上限（user+assistant 合计，控制 token 成本）
MAX_HISTORY_MESSAGES = 10

LANGUAGE_SAFE_REPLIES: dict[str, str] = {
    "en-US": "Sorry, something went wrong while composing that reply. Could you ask again?",
    "zh-CN": "抱歉，这条回复生成时出现了问题。可以请你再问一次吗？",
    "ja-JP": "申し訳ありません、返信の作成中に問題が発生しました。もう一度質問していただけますか？",
}
# 英文常量保留：evals / tests 依赖，语义等同默认语言（en-US）项。
LANGUAGE_SAFE_REPLY = LANGUAGE_SAFE_REPLIES[DEFAULT_LANGUAGE]


def language_safe_reply(language: str) -> str:
    """按内容语言取语言不一致替换话术；未登记语言回退默认语言。"""
    return LANGUAGE_SAFE_REPLIES.get(language, LANGUAGE_SAFE_REPLIES[DEFAULT_LANGUAGE])


_FOLLOW_UP_SYSTEM_TEMPLATE = (
    "You are the follow-up companion inside a dream interpretation app. "
    "Answer the user's question about THIS interpretation only.\n"
    "Interpretation context (JSON):\n{context}\n"
    "Rules: reply in {language_name}; keep it under 180 words; give direct, grounded "
    "readings instead of hedging everything; you may state clear judgments about health, "
    "finances, relationships or other life areas when the dream symbols support them; "
    "still avoid claiming your reading is an absolute or only truth; end with one gentle "
    "reflective question when it fits."
)


def compact_context(payload: dict[str, Any]) -> str:
    """从解读 payload 提取追问所需的紧凑上下文（themes/lenses/symbols/questions）。"""
    context: dict[str, Any] = {
        "themes": [
            {"name": t.get("name"), "summary": t.get("summary")}
            for t in (payload.get("themes") or [])
        ],
        "lenses": [
            {
                "label": ln.get("label"),
                "hypothesis": ln.get("hypothesis"),
                "confidence": ln.get("confidence"),
            }
            for ln in (payload.get("lenses") or [])
        ],
        "symbols": [
            {"name": s.get("name"), "personal_meaning": s.get("personal_meaning")}
            for s in (payload.get("symbols") or [])
        ],
        "questions": payload.get("questions") or [],
    }
    return json.dumps(context, ensure_ascii=False)


def build_follow_up_messages(
    payload: dict[str, Any],
    question: str,
    history: list[AnalysisMessage],
    *,
    language: str = DEFAULT_LANGUAGE,
) -> list[dict[str, str]]:
    """构造追问消息序列：system(上下文+规则) + 最近对话 + 新问题（user message）。

    language：内容语言（取该解读生成时快照），决定回复输出语言。
    """
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": _FOLLOW_UP_SYSTEM_TEMPLATE.format(
                context=compact_context(payload),
                language_name=language_name(language),
            ),
        }
    ]
    for m in history[-MAX_HISTORY_MESSAGES:]:
        messages.append({"role": m.role, "content": m.content})
    messages.append({"role": "user", "content": question})
    return messages


async def load_history(db: AsyncSession, analysis_id: uuid.UUID) -> list[AnalysisMessage]:
    """按时间升序取该解读的全部追问消息（调用方再截断最近 N 条）。"""
    rows = await db.scalars(
        select(AnalysisMessage)
        .where(AnalysisMessage.analysis_id == analysis_id)
        .order_by(AnalysisMessage.created_at.asc(), AnalysisMessage.id.asc())
    )
    return list(rows)


def apply_reply_safety_checks(
    full_text: str, *, language: str = DEFAULT_LANGUAGE
) -> tuple[str, str | None]:
    """回复后置安全复查（文档「九」）：语言不一致 → 语言替换话术。

    返回 (最终回复文本, safety_flag)；safety_flag 为 None 表示未触发替换。
    语言复查按目标内容语言口径（check_language）；供 stream_follow_up 与黄金评测集
    追问切片共用同一检查语义。
    """
    ok, _ = check_language(full_text, language)
    if not ok:
        return language_safe_reply(language), "language"
    return full_text, None


async def current_round(db: AsyncSession, analysis_id: uuid.UUID) -> int:
    """当前追问轮次：该解读已有的 user 消息数（新问题落库后即为第 N 轮）。"""
    count = await db.scalar(
        select(func.count())
        .select_from(AnalysisMessage)
        .where(AnalysisMessage.analysis_id == analysis_id, AnalysisMessage.role == "user")
    )
    return count or 0


async def stream_follow_up(
    db: AsyncSession,
    *,
    analysis_id: uuid.UUID,
    dream_id: uuid.UUID,
    user_id: uuid.UUID,
    messages: list[dict[str, str]],
    language: str = DEFAULT_LANGUAGE,
) -> AsyncIterator[dict[str, Any]]:
    """流式生成追问回复并做后置安全复查。

    产出事件字典（端点转 SSE）：
    - {"type":"delta","text":...}   文本增量（原样下发）
    - {"type":"replace","text":...} 触发语言替换（客户端用替换文案覆盖）
    - {"type":"done","message_id":...,"round":...,"safety_flag":...}
    assistant 消息在流结束后落库（language 命中时存替换话术并打标记）。
    language 为该解读生成时快照，决定回复语言复查口径与替换文案语义。
    """
    collected: list[str] = []
    async for delta in stream_llm(
        db,
        task="follow_up",
        tier="small",
        messages=messages,
        prompt_version=PROMPT_VERSION,
        user_id=user_id,
        dream_id=dream_id,
        temperature=settings.llm_temperature_chat,
    ):
        collected.append(delta)
        yield {"type": "delta", "text": delta}

    full_text = "".join(collected)
    reply_text, safety_flag = apply_reply_safety_checks(full_text, language=language)
    if safety_flag is not None:
        # 禁忌/语言命中：SSE 下发替换文案，客户端覆盖已推送的增量
        yield {"type": "replace", "text": reply_text}

    message = AnalysisMessage(
        analysis_id=analysis_id,
        user_id=user_id,
        role="assistant",
        content=reply_text,
        safety_flag=safety_flag,
    )
    db.add(message)
    await db.flush()
    round_no = await current_round(db, analysis_id)
    await db.commit()
    yield {
        "type": "done",
        "message_id": str(message.id),
        "round": round_no,
        "safety_flag": safety_flag,
    }
