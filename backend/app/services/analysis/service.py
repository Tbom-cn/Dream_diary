"""解读服务与后台任务（里程碑 6，文档「三、2 / 四、3 / 四、5 / 六、3」）。

- interpret_dream：后台任务，安全模式路由（文档「四、5」）：
  L2 → 中断解读，仅落 safety-only payload + safety_events（回填 analysis_id）；
  L1 → 仅心理学轨道（回避命理轨道）；L0 → 双轨默认集合；
- 生成重试循环：language 校验失败重生成 1 次，仍失败 → status=failed；
- 免费配额（文档「六、3」口径升级）：解读每日 3 次 / 每月 30 次，自然日按 users.timezone，
  口径为"成功完成的解读次数"（ready 行数，含同一梦境的重新生成；失败不占，等成功才计）。
"""

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.language import normalize_language
from app.db.base import to_naive_utc
from app.models import (
    ANALYSIS_STATUS_FAILED,
    ANALYSIS_STATUS_PENDING,
    ANALYSIS_STATUS_READY,
    Dream,
    DreamAnalysis,
    DreamVisibility,
    SafetyEvent,
)
from app.models.safety_event import SAFETY_SOURCE_DREAM
from app.services.analysis.lens_registry import default_lens_ids, psychology_only_ids
from app.services.analysis.prompts import PROMPT_VERSION, build_messages
from app.services.analysis.schema import InterpretationLlmOut
from app.services.analysis.validator import (
    ValidationFailure,
    build_safety_only_payload,
    validate_and_build,
)
from app.services.llm.gateway import LlmGatewayError, call_llm
from app.services.rag import retrieve_context
from app.services.safety.guardrail import SafetyLevel, detect_safety
from app.tasks.runner import register_task

logger = logging.getLogger(__name__)


async def count_ready_analyses(
    session: AsyncSession, user_id: uuid.UUID, since_utc: datetime
) -> int:
    """自 since_utc 以来该用户成功完成的解读次数（每次解读占 1 次配额，
    含同一梦境的重新生成；pending / failed 不计，失败重试不白扣）。"""
    return await session.scalar(
        select(func.count())
        .select_from(DreamAnalysis)
        .join(Dream, Dream.id == DreamAnalysis.dream_id)
        .where(
            Dream.user_id == user_id,
            DreamAnalysis.status == ANALYSIS_STATUS_READY,
            DreamAnalysis.created_at >= since_utc,
        )
    ) or 0


def dream_content_hash(dream: Dream, fragment_texts: list[str] | None = None) -> str:
    """解读内容指纹：正文 + 片段拼接的 sha256（与安全检测 check_text 同构）。

    解读落库时快照当时的正文+片段；GET 解读时与当前内容比对，不一致 → 解读过时
    （is_stale=True，正文/片段被编辑过，解读基于旧文本）。
    """
    if fragment_texts is None:
        fragment_texts = [f.text for f in dream.fragments]
    check_text = "\n".join(
        t for t in [dream.content, *fragment_texts] if t and t.strip()
    )
    return hashlib.sha256(check_text.encode("utf-8")).hexdigest()


async def check_analysis_quota(session: AsyncSession, user) -> bool:
    """免费配额检查：每日 / 每月任一超限即拒绝（文档「六、3」口径升级）。

    自然日按 users.timezone；口径为"成功完成的解读次数"（ready 行数）——
    同一梦境重新生成同样占 1 次配额；pending / failed 不计，失败重试不白扣。
    """
    try:
        tz = ZoneInfo(user.timezone)
    except Exception:
        tz = UTC
    now_local = datetime.now(tz)
    day_start = to_naive_utc(now_local.replace(hour=0, minute=0, second=0, microsecond=0))
    month_start = to_naive_utc(
        now_local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    )
    if (
        await count_ready_analyses(session, user.id, month_start)
        >= settings.analysis_monthly_quota
    ):
        return False
    return (
        await count_ready_analyses(session, user.id, day_start)
        < settings.analysis_daily_quota
    )


async def _generate(
    session: AsyncSession,
    dream: Dream,
    verdict,
    enabled_lens_ids: tuple[str, ...],
    language: str,
) -> tuple[dict, str, str]:
    """调用网关生成解读并做后置校验；language 校验失败重生成 1 次。

    language 为生成时语言快照（dream_analyses.language），贯穿 prompt 与校验器。
    返回 (payload, model_used, prompt_version)；重试耗尽抛 ValidationFailure，
    网关候选链耗尽抛 LlmGatewayError（Schema 失败的重试由网关承担）。
    """
    # RAG 上下文检索（B6）：嵌入可用 → 语义 top_k（标注来源）；
    # 否则回退近 30 天梦境标题（personal_meaning / links 参照，文档「三、2」注）
    context_notes = await retrieve_context(session, dream)
    fragment_texts = [f.text for f in dream.fragments]
    rejection: str | None = None
    last_failure: ValidationFailure | None = None
    for _ in range(2):  # 初次 + 重生成 1 次（文档「三、2」校验规则 2）
        messages = build_messages(
            title=dream.title,
            content=dream.content,
            emotion_primary=dream.emotion_primary.value,
            emotion_intensity=dream.emotion_intensity,
            enabled_lens_ids=enabled_lens_ids,
            context_notes=context_notes,
            fragments=fragment_texts,
            rejection_note=rejection,
            language=language,
        )
        result = await call_llm(
            session,
            task="interpretation",
            tier="medium",
            messages=messages,
            prompt_version=PROMPT_VERSION,
            schema=InterpretationLlmOut,
            user_id=dream.user_id,
            dream_id=dream.id,
            timeout=settings.llm_timeout_interpretation_seconds,
        )
        try:
            payload = validate_and_build(
                result.data,
                verdict=verdict,
                allowed_lens_ids=enabled_lens_ids,
                language=language,
            )
            return payload, result.model_used, result.prompt_version
        except ValidationFailure as exc:
            if exc.reason == "language":
                rejection = exc.reason
                last_failure = exc
                continue
            raise
    assert last_failure is not None
    raise last_failure


@register_task("interpret_dream")
async def interpret_dream(ctx: dict, analysis_id: uuid.UUID, session_factory=None) -> None:
    """后台任务：完成 pending 解读（安全路由 → 生成/中断 → 切换 current）。

    首参 ctx 为 ARQ worker 注入的任务上下文（dev 内联形态传 {}），下同。
    """
    import app.db.session as db_session_mod  # 延迟导入：支持测试替换会话工厂

    factory = session_factory or db_session_mod.AsyncSessionLocal
    async with factory() as session:
        analysis = await session.get(DreamAnalysis, analysis_id)
        if analysis is None or analysis.status != ANALYSIS_STATUS_PENDING:
            return
        dream = await session.get(Dream, analysis.dream_id)
        if dream is None:
            return

        # 服务端权威安全判定（不信任既有标记，内容可能已被编辑；片段文本一并检测）
        fragment_texts = [f.text for f in dream.fragments]
        check_text = "\n".join(
            t for t in [dream.content, *fragment_texts] if t and t.strip()
        )
        verdict = await detect_safety(check_text)
        # 生成时语言快照（请求已归一化落库；此处再归一化兜底）
        language = normalize_language(analysis.language)
        try:
            if verdict.level is SafetyLevel.L2:
                # 中断解读：不调 LLM，仅安全引导；梦境置高风险/私有 + safety_events 回填
                payload = build_safety_only_payload(verdict.flag_type, language)
                model_used = None
                lens_set = "none"
                if not dream.is_high_risk:
                    dream.is_high_risk = True
                dream.visibility = DreamVisibility.private
                session.add(
                    SafetyEvent(
                        dream_id=dream.id,
                        flag_type=verdict.flag_type,
                        analysis_id=analysis.id,
                        source=SAFETY_SOURCE_DREAM,
                    )
                )
            else:
                enabled = (
                    psychology_only_ids()
                    if verdict.level is SafetyLevel.L1
                    else default_lens_ids()
                )
                payload, model_used, prompt_version = await _generate(
                    session, dream, verdict, enabled, language
                )
                lens_set = ",".join(enabled)
                analysis.prompt_version = prompt_version
        except (ValidationFailure, LlmGatewayError) as exc:
            # 重试/降级耗尽：明确失败态，前端展示失败与重试入口（文档「二」）。
            # 首次解读失败 → 置为 current（否则 GET 永远 404，拿不到失败态）；
            # 重新生成失败 → 既有 current 版本保持不变（失败不影响既有版本）。
            analysis.status = ANALYSIS_STATUS_FAILED
            existing_current = await session.scalar(
                select(DreamAnalysis.id).where(
                    DreamAnalysis.dream_id == analysis.dream_id,
                    DreamAnalysis.is_current.is_(True),
                    DreamAnalysis.id != analysis.id,
                )
            )
            if existing_current is None:
                analysis.is_current = True
            await session.commit()
            logger.warning("interpret_dream failed: analysis=%s error=%s", analysis_id, exc)
            return

        # 成功：切换 current（旧版本保留以支撑解读重新生成率指标）
        await session.execute(
            update(DreamAnalysis)
            .where(
                DreamAnalysis.dream_id == analysis.dream_id,
                DreamAnalysis.is_current.is_(True),
                DreamAnalysis.id != analysis.id,
            )
            .values(is_current=False)
        )
        analysis.payload = payload
        analysis.status = ANALYSIS_STATUS_READY
        analysis.model_used = model_used
        analysis.lens_set = lens_set
        analysis.is_current = True
        # 内容指纹快照：解读基于此刻的正文+片段，后续编辑即可判定过时（is_stale）
        analysis.content_hash = dream_content_hash(dream, fragment_texts)
        await session.commit()
