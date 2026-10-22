"""解读路由（里程碑 6）：发起 / 重新生成 / 轮询 / 满意度反馈 / 多轮追问。

- POST /api/v1/dreams/{id}/analysis：异步发起解读 → 202 pending，后台任务完成；
- POST /api/v1/dreams/{id}/analysis/regenerate：新增版本并切换 current；
- GET /api/v1/dreams/{id}/analysis：当前版本（前端 3s 间隔兜底轮询，上限 60s）；
- POST /api/v1/analyses/{id}/feedback：upsert 满意度反馈（帮助性数据源）；
- POST /api/v1/analyses/{id}/messages：追问 → SSE 流式回复（start/delta/replace/
  done/error 事件；L2 安全拦截 422、限流 429、禁忌/语言命中下发 replace）；
- GET /api/v1/analyses/{id}/messages：追问历史（前端恢复对话用）；
- 所有权隔离：非本人资源一律 404（不泄露存在性）；
- 免费配额（文档「六、3」）：每日 3 / 每月 30，超限 429；每次成功解读占 1 次
  （含重新生成，失败不占，见 services/analysis/service.py）；
- GET 返回 is_stale：解读落库快照 content_hash 与当前正文/片段不一致（编辑过）→ True。
"""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import record_event
from app.core.language import normalize_language
from app.db.base import utc_now
from app.db.session import get_db
from app.models import (
    ANALYSIS_STATUS_PENDING,
    ANALYSIS_STATUS_READY,
    AnalysisFeedback,
    AnalysisMessage,
    Dream,
    DreamAnalysis,
    SafetyEvent,
    User,
)
from app.models.safety_event import SAFETY_SOURCE_FOLLOWUP
from app.routers.auth import get_current_user
from app.schemas.analysis import (
    AnalysisFeedbackIn,
    AnalysisFeedbackOut,
    AnalysisMessageOut,
    AnalysisOut,
    FollowUpIn,
)
from app.services.analysis import chat
from app.services.analysis.lens_registry import default_lens_ids
from app.services.analysis.prompts import PROMPT_VERSION
from app.services.analysis.schema import SCHEMA_VERSION
from app.services.analysis.service import check_analysis_quota, dream_content_hash
from app.services.llm.gateway import (
    LlmGatewayError,
    LlmRateLimitError,
    ensure_user_rate_limit,
)
from app.services.safety.guardrail import (
    DREAM_FOLLOWUP_CONTEXT,
    SafetyLevel,
    detect_safety,
)
from app.tasks.runner import run_in_background

router = APIRouter(prefix="/api/v1", tags=["analysis"])


async def _get_owned_dream(dream_id: uuid.UUID, user: User, db: AsyncSession) -> Dream:
    dream = await db.scalar(
        select(Dream).where(
            Dream.id == dream_id,
            Dream.user_id == user.id,
            Dream.deleted_at.is_(None),
        )
    )
    if dream is None:
        raise HTTPException(status_code=404, detail="dream_not_found")
    return dream


async def _get_current_analysis(dream_id: uuid.UUID, db: AsyncSession) -> DreamAnalysis | None:
    """当前展示版本（is_current）；pending / ready / failed 均可为 current。"""
    return await db.scalar(
        select(DreamAnalysis).where(
            DreamAnalysis.dream_id == dream_id,
            DreamAnalysis.is_current.is_(True),
        )
    )


async def _get_display_analysis(dream_id: uuid.UUID, db: AsyncSession) -> DreamAnalysis | None:
    """轮询/展示版本：优先返回进行中的 pending 新版本，否则回退 current。

    重新生成的新版本在完成前不切换 current（失败不影响既有版本），若 GET 只返回旧
    的 current，前端会误判生成已结束而停止轮询，表现为旧语言解读一直不更新。故这里
    优先返回 pending，让前端继续展示"生成中"并轮询至 ready。
    与 create 的 in-flight 守卫一致，仅认 10 分钟内的 pending，避免服务重启遗留的
    孤儿 pending 永久卡住轮询。
    """
    pending = await db.scalar(
        select(DreamAnalysis)
        .where(
            DreamAnalysis.dream_id == dream_id,
            DreamAnalysis.status == ANALYSIS_STATUS_PENDING,
            DreamAnalysis.created_at >= utc_now() - timedelta(minutes=10),
        )
        .order_by(DreamAnalysis.version.desc())
    )
    if pending is not None:
        return pending
    return await _get_current_analysis(dream_id, db)


async def _next_version(dream_id: uuid.UUID, db: AsyncSession) -> int:
    return (
        await db.scalar(
            select(func.max(DreamAnalysis.version)).where(
                DreamAnalysis.dream_id == dream_id
            )
        )
        or 0
    ) + 1


async def _start_analysis(
    dream: Dream,
    user: User,
    *,
    is_regenerate: bool,
    background_tasks: BackgroundTasks,
    db: AsyncSession,
    language: str | None = None,
) -> AnalysisOut:
    """创建 pending 解读行并提交后台任务（create 与 regenerate 共用）。

    language：内容语言来源优先级 query → users.language → DEFAULT_LANGUAGE；
    归一化后快照进 dream_analyses.language，异步任务据此构造 prompt。
    """
    resolved_language = normalize_language(language or user.language)
    analysis = DreamAnalysis(
        dream_id=dream.id,
        version=await _next_version(dream.id, db),
        is_current=False,  # 完成后才切换 current，失败不影响既有版本
        status=ANALYSIS_STATUS_PENDING,
        schema_version=SCHEMA_VERSION,
        prompt_version=PROMPT_VERSION,
        lens_set=",".join(default_lens_ids()),  # 实际集合由后台任务按安全模式写回
        language=resolved_language,
    )
    db.add(analysis)
    await db.flush()

    if is_regenerate:
        await record_event(
            db,
            "analysis_regenerate",
            user_id=user.id,
            props={"dream_id": str(dream.id), "retry_index": analysis.version - 1},
        )
    else:
        await record_event(
            db,
            "analysis_request",
            user_id=user.id,
            props={"dream_id": str(dream.id), "lens_set": analysis.lens_set},
        )
    await db.commit()

    run_in_background(background_tasks, "interpret_dream", analysis_id=analysis.id)  # type: ignore[arg-type]
    return AnalysisOut.model_validate(analysis)


@router.post("/dreams/{dream_id}/analysis", response_model=AnalysisOut, status_code=202)
async def create_analysis(
    dream_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    language: str | None = Query(default=None, description="内容语言（如 en-US / zh-CN / ja-JP）"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisOut:
    """发起解读：立即返回 pending；已有进行中/完成解读则 409（重试走 failed 态）。"""
    dream = await _get_owned_dream(dream_id, current_user, db)
    existing = await _get_current_analysis(dream.id, db)
    if existing is not None and existing.status in (ANALYSIS_STATUS_PENDING, ANALYSIS_STATUS_READY):
        raise HTTPException(status_code=409, detail="analysis_exists")
    # 进行中守卫：pending 行要等后台任务完成才置 current，仅查 current 会漏掉
    # 生成中的解读 → 同一梦境被并发发起多个后台任务（SQLite 下互相争写锁）。
    # 超过 10 分钟的孤儿 pending（如服务重启中断任务）视为失效，不永久锁死重试。
    in_flight = await db.scalar(
        select(DreamAnalysis.id).where(
            DreamAnalysis.dream_id == dream.id,
            DreamAnalysis.status == ANALYSIS_STATUS_PENDING,
            DreamAnalysis.created_at >= utc_now() - timedelta(minutes=10),
        )
    )
    if in_flight is not None:
        raise HTTPException(status_code=409, detail="analysis_in_progress")
    # 免费配额：每次成功解读占 1 次（重新生成同样计入，失败不占）
    if not await check_analysis_quota(db, current_user):
        raise HTTPException(status_code=429, detail="analysis_quota_exceeded")
    return await _start_analysis(
        dream,
        current_user,
        is_regenerate=False,
        background_tasks=background_tasks,
        db=db,
        language=language,
    )


@router.post(
    "/dreams/{dream_id}/analysis/regenerate", response_model=AnalysisOut, status_code=202
)
async def regenerate_analysis(
    dream_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    language: str | None = Query(default=None, description="内容语言（如 en-US / zh-CN / ja-JP）"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisOut:
    """重新生成：新增版本；无既有解读或解读进行中 → 409。"""
    dream = await _get_owned_dream(dream_id, current_user, db)
    current = await _get_current_analysis(dream.id, db)
    if current is None or current.status not in (ANALYSIS_STATUS_PENDING, ANALYSIS_STATUS_READY):
        raise HTTPException(status_code=409, detail="no_analysis_to_regenerate")
    if current.status == ANALYSIS_STATUS_PENDING:
        raise HTTPException(status_code=409, detail="analysis_in_progress")
    # 重新生成同样占 1 次配额（失败不占，检查在发起时、计入在完成时）
    if not await check_analysis_quota(db, current_user):
        raise HTTPException(status_code=429, detail="analysis_quota_exceeded")
    return await _start_analysis(
        dream,
        current_user,
        is_regenerate=True,
        background_tasks=background_tasks,
        db=db,
        language=language,
    )


@router.get("/dreams/{dream_id}/analysis", response_model=AnalysisOut)
async def get_analysis(
    dream_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisOut:
    """当前解读（轮询端点）：pending → 继续轮询；ready / failed → 停止轮询。

    ready 时附带 is_stale：解读基于的内容（正文+片段）与当前不一致（编辑过）→ True，
    前端据此提示「内容已更新，解读可能过时」并提供重新生成入口。
    """
    dream = await _get_owned_dream(dream_id, current_user, db)
    analysis = await _get_display_analysis(dream.id, db)
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis_not_found")
    out = AnalysisOut.model_validate(analysis)
    if analysis.status == ANALYSIS_STATUS_READY:
        # pending 新版本轮询期间无意义（恒 False）；NULL 指纹（存量解读）不过时
        out.is_stale = analysis.content_hash is not None and (
            analysis.content_hash != dream_content_hash(dream)
        )
    return out


@router.post(
    "/analyses/{analysis_id}/feedback",
    response_model=AnalysisFeedbackOut,
    status_code=200,
)
async def submit_feedback(
    analysis_id: uuid.UUID,
    payload: AnalysisFeedbackIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisFeedbackOut:
    """满意度反馈（upsert，重复提交覆盖）；写 analysis_feedback 服务端权威埋点。"""
    analysis = await db.scalar(
        select(DreamAnalysis)
        .join(Dream, Dream.id == DreamAnalysis.dream_id)
        .where(DreamAnalysis.id == analysis_id, Dream.user_id == current_user.id)
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis_not_found")

    feedback = await db.scalar(
        select(AnalysisFeedback).where(
            AnalysisFeedback.analysis_id == analysis_id,
            AnalysisFeedback.user_id == current_user.id,
        )
    )
    if feedback is None:
        feedback = AnalysisFeedback(
            analysis_id=analysis_id,
            user_id=current_user.id,
            helpful=payload.helpful,
            reason_code=payload.reason_code,
        )
        db.add(feedback)
    else:
        feedback.helpful = payload.helpful
        feedback.reason_code = payload.reason_code

    await record_event(
        db,
        "analysis_feedback",
        user_id=current_user.id,
        props={
            "dream_id": str(analysis.dream_id),
            "helpful": payload.helpful,
            "reason_code": payload.reason_code,
        },
    )
    await db.commit()
    return AnalysisFeedbackOut(
        analysis_id=analysis_id,
        helpful=payload.helpful,
        reason_code=payload.reason_code,
    )


async def _get_owned_analysis(
    analysis_id: uuid.UUID, user: User, db: AsyncSession
) -> DreamAnalysis:
    """本人 + 梦境未删除的解读（所有权隔离：非本人一律 404）。"""
    analysis = await db.scalar(
        select(DreamAnalysis)
        .join(Dream, Dream.id == DreamAnalysis.dream_id)
        .where(
            DreamAnalysis.id == analysis_id,
            Dream.user_id == user.id,
            Dream.deleted_at.is_(None),
        )
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis_not_found")
    return analysis


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _reply_stream(
    db: AsyncSession,
    *,
    analysis_id: uuid.UUID,
    dream_id: uuid.UUID,
    user_id: uuid.UUID,
    messages: list[dict[str, str]],
    language: str,
) -> AsyncIterator[str]:
    """SSE 生成器：delta 实时下发；网关耗尽 → error 事件（HTTP 头已发出，状态码固定 200）。"""
    try:
        async for event in chat.stream_follow_up(
            db,
            analysis_id=analysis_id,
            dream_id=dream_id,
            user_id=user_id,
            messages=messages,
            language=language,
        ):
            yield _sse(event)
    except LlmGatewayError:
        # 候选链耗尽：用户消息已落库，前端可原问题重试
        yield _sse({"type": "error", "code": "llm_unavailable"})


@router.post("/analyses/{analysis_id}/messages", status_code=200)
async def post_follow_up(
    analysis_id: uuid.UUID,
    payload: FollowUpIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """多轮追问（文档「三、1」）：SSE 流式回复。

    预检（HTTP 状态码语义在 200 前确定）：
    - 解读需 ready 且为 current，否则 409；
    - 问题命中 L2 安全规则 → 422 + safety_events（回填 analysis_id）；
    - 用户级限流超限 → 429（ensure_user_rate_limit 只检查不记数）。
    """
    analysis = await _get_owned_analysis(analysis_id, current_user, db)
    if analysis.status != ANALYSIS_STATUS_READY or not analysis.is_current:
        raise HTTPException(status_code=409, detail="analysis_not_ready")

    question = payload.content.strip()
    if not question:
        raise HTTPException(status_code=422, detail="empty_question")

    # 服务端权威安全判定：L2（自伤/暴力/创伤）直接拦截，不调 LLM
    # 追问脱离梦境正文，附带语境供通道 B 区分梦境叙事与现实风险
    verdict = await detect_safety(question, context=DREAM_FOLLOWUP_CONTEXT)
    if verdict.level is SafetyLevel.L2:
        # 追问命中 L2 也纳入转介链路：把梦境置高风险，使前端可复用 GET /referrals
        # 渲染危机转介卡片（与梦境主体链路一致）；事件标记 source=followup，
        # 不参与转介展示率与红线 1（展示率口径仅统计梦境主体记录）。
        # 追问不改变梦境可见性（与创建/编辑链路的强制私有不同）。
        dream = await db.get(Dream, analysis.dream_id)
        if dream is not None and not dream.is_high_risk:
            dream.is_high_risk = True
        db.add(
            SafetyEvent(
                dream_id=analysis.dream_id,
                flag_type=verdict.flag_type,
                analysis_id=analysis.id,
                source=SAFETY_SOURCE_FOLLOWUP,
            )
        )
        await db.commit()
        raise HTTPException(status_code=422, detail="safety_blocked")

    try:
        await ensure_user_rate_limit(current_user.id)
    except LlmRateLimitError:
        raise HTTPException(status_code=429, detail="rate_limited") from None

    # 问题先落库（流式失败也不丢对话），轮次 = 既有 user 消息数 + 1
    history = await chat.load_history(db, analysis.id)
    db.add(
        AnalysisMessage(
            analysis_id=analysis.id,
            user_id=current_user.id,
            role="user",
            content=question,
        )
    )
    await db.flush()
    round_no = await chat.current_round(db, analysis.id)
    await record_event(
        db,
        "analysis_reply",
        user_id=current_user.id,
        props={"dream_id": str(analysis.dream_id), "round": round_no},
    )
    await db.commit()

    # 内容语言取解读生成时快照（历史解读不随用户之后切换语言而错位）
    language = normalize_language(analysis.language)
    llm_messages = chat.build_follow_up_messages(
        analysis.payload or {}, question, history, language=language
    )
    return StreamingResponse(
        _reply_stream(
            db,
            analysis_id=analysis.id,
            dream_id=analysis.dream_id,
            user_id=current_user.id,
            messages=llm_messages,
            language=language,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/analyses/{analysis_id}/messages", response_model=list[AnalysisMessageOut])
async def list_follow_up_messages(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnalysisMessageOut]:
    """追问历史（升序）：前端恢复对话与轮次展示。"""
    analysis = await _get_owned_analysis(analysis_id, current_user, db)
    rows = await db.scalars(
        select(AnalysisMessage)
        .where(AnalysisMessage.analysis_id == analysis.id)
        .order_by(AnalysisMessage.created_at.asc(), AnalysisMessage.id.asc())
    )
    return [AnalysisMessageOut.model_validate(m) for m in rows]
