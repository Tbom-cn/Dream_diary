/**
 * 梦境解读页（里程碑 6 + A2 追问，/app/dreams/:dreamId/analysis）：
 * - 首次进入：GET 无解读（404 analysis_not_found）时自动 POST 发起解读；
 * - pending：3s 轮询现行解读，最长 60s，超时提供手动刷新；
 * - ready：按轨道分区渲染 payload（心理学/神经科学/象征命理），
 *   原样展示服务端注入的免责声明，safety.flag != none 时展示危机卡片；
 *   追问聊天 SSE 流式渲染（delta/replace/done/error）；
 * - failed：失败说明 + 重试（走 create 端点：failed 态 regenerate 必然 409）；
 * - 反馈：helpful 幂等 upsert，helpful=false 展开预设 reason_code。
 */
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ApiError,
  ackSafetyEvent,
  contentLanguage,
  getAnalysis,
  getDream,
  getSafetyReferrals,
  listFollowUpMessages,
  regenerateAnalysis,
  referralCountry,
  requestAnalysis,
  streamFollowUpReply,
  submitAnalysisFeedback,
} from '@/lib/api'
import { track } from '@/lib/tracking'
import type { Analysis, AnalysisLensTrack } from '@/types'

/** pending 轮询节奏：5s 一次，最长 300s（推理模型解读单次最长 120s，偶发重试更久；超时后停止自动轮询，提供手动刷新） */
const POLL_INTERVAL_MS = 5000
const POLL_MAX_MS = 300_000

/** 视角轨道的固定展示顺序（payload.lenses 已按服务端顺序返回，这里仅用于分区） */
const TRACK_ORDER: AnalysisLensTrack[] = ['psychology', 'neuroscience', 'symbolic', 'metaphysical']

/** 反馈预设 reason_code（与服务端 max_length=32 约定对齐） */
const FEEDBACK_REASONS = [
  'wrong_tone',
  'inaccurate',
  'too_generic',
  'nonsense',
  'too_mystical',
  'no_actionable',
  'other',
] as const

/** 通用分区卡片：标题 + 内容 */
function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card p-4 sm:p-6">
      <h2 className="text-lg font-semibold text-ink mb-4">{title}</h2>
      {children}
    </section>
  )
}

/** 追问单条渲染消息（本地流式态：末条 assistant content 为空时显示输入中） */
interface ChatMessage {
  role: string
  content: string
}

/** 追问问题长度上限（与服务端 FollowUpIn max_length 一致） */
const FOLLOWUP_MAX_CHARS = 500

/**
 * 多轮追问聊天（A2，仅 ready 态渲染）：
 * - 进入时拉取历史（失败静默降级，可继续新追问）；
 * - 发送后 SSE 流式渲染：delta 追加、replace 安全话术覆盖、done 收尾；
 * - 预检错误（409 未就绪 / 422 安全拦截 / 429 限流）服务端未落库该轮对话，
 *   回滚本地乐观消息并还原输入；SSE error 事件时用户消息已落库，保留供重试。
 */
function FollowUpChat({
  analysisId,
  onSafetyBlocked,
}: {
  analysisId: string
  onSafetyBlocked: () => void
}) {
  const { t } = useTranslation()
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)

  // 追问历史（升序）：失败不阻塞新追问
  useEffect(() => {
    let cancelled = false
    listFollowUpMessages(analysisId)
      .then((rows) => {
        if (cancelled) return
        setMessages(rows.map((row) => ({ role: row.role, content: row.content })))
      })
      .catch(() => {
        /* 历史加载失败：静默降级 */
      })
      .finally(() => {
        if (!cancelled) setHistoryLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [analysisId])

  // 新消息/流式期间滚动到底部
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  /** 移除末尾空 assistant 占位（流失败/预检失败时） */
  const dropEmptyAssistant = () => {
    setMessages((prev) => {
      const last = prev[prev.length - 1]
      return last?.role === 'assistant' && last.content === '' ? prev.slice(0, -1) : prev
    })
  }

  const send = async () => {
    const question = input.trim()
    if (!question || streaming) return
    setError(null)
    setInput('')
    setMessages((prev) => [...prev, { role: 'user', content: question }, { role: 'assistant', content: '' }])
    setStreaming(true)
    try {
      await streamFollowUpReply(analysisId, question, (event) => {
        if (event.type === 'delta') {
          setMessages((prev) => {
            const next = [...prev]
            const last = next[next.length - 1]
            if (last?.role === 'assistant') {
              next[next.length - 1] = { ...last, content: last.content + event.text }
            }
            return next
          })
        } else if (event.type === 'replace') {
          // 禁忌/语言命中：服务端下发安全话术，覆盖已推送的增量
          setMessages((prev) => {
            const next = [...prev]
            const last = next[next.length - 1]
            if (last?.role === 'assistant') next[next.length - 1] = { ...last, content: event.text }
            return next
          })
        } else if (event.type === 'error') {
          // llm_unavailable：用户消息已在服务端落库，保留以便原问题重试
          setError(t('analysis.followUp.errors.unavailable'))
          dropEmptyAssistant()
        }
        // done：文本已完整，无需处理
      })
    } catch (err) {
      // 预检失败：服务端未落库该轮对话，回滚本地乐观消息并还原输入
      dropEmptyAssistant()
      setMessages((prev) => {
        const last = prev[prev.length - 1]
        return last?.role === 'user' && last.content === question ? prev.slice(0, -1) : prev
      })
      setInput(question)
      if (err instanceof ApiError && err.status === 422 && err.detail === 'safety_blocked') {
        setError(t('analysis.followUp.errors.safety'))
        // 追问命中 L2：服务端已置梦境高风险，通知父组件拉取转介资源并渲染危机卡片
        onSafetyBlocked()
      } else if (err instanceof ApiError && err.status === 429) {
        setError(t('analysis.followUp.errors.rateLimited'))
      } else if (err instanceof ApiError && err.status === 409) {
        setError(t('analysis.followUp.errors.notReady'))
      } else {
        setError(t('analysis.followUp.errors.generic'))
      }
    } finally {
      setStreaming(false)
    }
  }

  return (
    <Section title={t('analysis.followUp.title')}>
      <p className="text-sm text-ink-light mb-4">{t('analysis.followUp.subtitle')}</p>

      {(messages.length > 0 || !historyLoaded) && (
        <div
          ref={listRef}
          className="mb-4 max-h-96 space-y-3 overflow-y-auto rounded-lg bg-surface-light p-4"
        >
          {messages.map((message, i) => {
            const isThinking =
              message.role === 'assistant' && message.content === '' && streaming && i === messages.length - 1
            return (
              <div
                key={`${i}-${message.role}`}
                className={message.role === 'user' ? 'flex justify-end' : 'flex justify-start'}
              >
                <div
                  className={
                    message.role === 'user'
                      ? 'max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-primary-500 px-4 py-2.5 text-sm text-white'
                      : 'max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-bl-sm border border-surface-dark bg-white px-4 py-2.5 text-sm text-ink'
                  }
                >
                  {isThinking ? (
                    <span className="text-ink-light">{t('analysis.followUp.thinking')}</span>
                  ) : (
                    message.content
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {error && <p className="mb-3 text-sm text-error-dark">{error}</p>}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value.slice(0, FOLLOWUP_MAX_CHARS))}
          onKeyDown={(e) => {
            // Enter 发送、Shift+Enter 换行；组合输入法回车不触发
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              void send()
            }
          }}
          rows={2}
          maxLength={FOLLOWUP_MAX_CHARS}
          disabled={streaming}
          placeholder={t('analysis.followUp.placeholder')}
          aria-label={t('analysis.followUp.placeholder')}
          className="flex-1 resize-none rounded-lg border border-surface-dark bg-white px-4 py-2.5 text-base text-ink placeholder:text-ink-light focus:outline-none focus:ring-2 focus:ring-primary-300 disabled:opacity-60 sm:text-sm"
        />
        <button
          type="button"
          onClick={() => void send()}
          disabled={streaming || input.trim().length === 0}
          className="btn btn-primary w-full sm:w-auto sm:self-end"
        >
          {streaming ? t('analysis.followUp.sending') : t('analysis.followUp.send')}
        </button>
      </div>
      <p className="mt-2 text-right text-xs text-ink-light">
        {input.length}/{FOLLOWUP_MAX_CHARS}
      </p>
    </Section>
  )
}

export default function Analysis() {
  const { t } = useTranslation()
  const { dreamId = '' } = useParams()
  const queryClient = useQueryClient()

  const [pollTimedOut, setPollTimedOut] = useState(false)
  const [feedbackDone, setFeedbackDone] = useState(false)
  const [showReasons, setShowReasons] = useState(false)
  const [acknowledged, setAcknowledged] = useState(false)
  // 追问命中 L2：置位后拉取转介资源并在追问区渲染危机卡片
  const [followUpSafetyBlocked, setFollowUpSafetyBlocked] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  /** pending 轮询窗口起点：状态切换为 pending 时重置（自动发起/重新生成/重试） */
  const pollStartRef = useRef(Date.now())

  // 进入页面埋点
  useEffect(() => {
    track('analysis_view')
  }, [])

  // 现行解读：无解读时自动发起（409 说明他处已在生成，回退查询即可）
  const analysisQuery = useQuery({
    queryKey: ['analysis', dreamId],
    queryFn: async () => {
      try {
        return await getAnalysis(dreamId)
      } catch (err) {
        if (err instanceof ApiError && err.status === 404 && err.detail === 'analysis_not_found') {
          try {
            return await requestAnalysis(dreamId)
          } catch (startErr) {
            if (startErr instanceof ApiError && startErr.status === 409) {
              return getAnalysis(dreamId)
            }
            throw startErr
          }
        }
        throw err
      }
    },
    retry: false,
    refetchInterval: (query) => {
      const data = query.state.data as Analysis | undefined
      if (data?.status !== 'pending') return false
      return Date.now() - pollStartRef.current < POLL_MAX_MS ? POLL_INTERVAL_MS : false
    },
  })

  const analysis = analysisQuery.data
  const status = analysis?.status
  const payload = analysis?.payload ?? null
  const safetyFlag = payload?.safety.flag ?? 'none'

  useEffect(() => {
    if (status === 'pending') pollStartRef.current = Date.now()
    setPollTimedOut(false)
    if (status !== 'pending') return
    const timer = setTimeout(() => setPollTimedOut(true), POLL_MAX_MS)
    return () => clearTimeout(timer)
  }, [status])

  // 梦境标题（展示上下文用，失败不阻塞解读主流程）
  const dreamQuery = useQuery({
    queryKey: ['dream', dreamId],
    queryFn: () => getDream(dreamId),
    retry: false,
  })

  // 危机转介：解读命中 flag 或追问命中 L2 时拉取；失败静默降级为静态关怀文案
  // country 按 UI 语言推导（referralCountry()），语言与地区不一致时按语言近似
  const referralsQuery = useQuery({
    queryKey: ['safety', 'referrals', dreamId, referralCountry()],
    queryFn: () => getSafetyReferrals(dreamId, referralCountry()),
    enabled: safetyFlag !== 'none' || followUpSafetyBlocked,
    retry: false,
  })

  const ackMutation = useMutation({
    mutationFn: (eventId: string) => ackSafetyEvent(eventId),
    onSuccess: () => setAcknowledged(true),
  })

  // 重新生成 / 失败重试（同一入口；regenerate 同样占 1 次配额，成功后直接写入 pending 数据恢复轮询）
  const regenerateMutation = useMutation({
    mutationFn: () => regenerateAnalysis(dreamId),
    onSuccess: (data) => {
      setActionError(null)
      queryClient.setQueryData(['analysis', dreamId], data)
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 429) {
        setActionError(t('analysis.errors.quota'))
      } else if (err instanceof ApiError && err.status === 409) {
        setActionError(t('analysis.errors.inProgress'))
      } else {
        setActionError(t('analysis.errors.generic'))
      }
    },
  })

  const handleRegenerate = () => {
    track('analysis_regenerate')
    regenerateMutation.mutate()
  }

  // failed 重试（审计修复）：failed 态下 regenerate 端点必然 409（no_analysis_to_regenerate），
  // 必须改走 create 端点 POST /dreams/{id}/analysis（服务端对 failed 态允许重发，不占新配额）
  const retryCreateMutation = useMutation({
    mutationFn: () => requestAnalysis(dreamId),
    onSuccess: (data) => {
      setActionError(null)
      queryClient.setQueryData(['analysis', dreamId], data)
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 429) {
        setActionError(t('analysis.errors.quota'))
      } else if (err instanceof ApiError && err.status === 409) {
        // analysis_exists：他处已有 pending/ready 解读，回读恢复轮询
        void analysisQuery.refetch()
      } else {
        setActionError(t('analysis.errors.generic'))
      }
    },
  })

  const handleRetryFromFailed = () => {
    track('analysis_retry')
    retryCreateMutation.mutate()
  }

  // 反馈（幂等 upsert）
  const feedbackMutation = useMutation({
    mutationFn: (input: { helpful: boolean; reason_code?: string }) =>
      submitAnalysisFeedback(analysis!.id, input),
    onSuccess: () => {
      setFeedbackDone(true)
      setShowReasons(false)
    },
  })

  const handleFeedback = (helpful: boolean) => {
    track('analysis_feedback', { helpful })
    if (helpful) {
      feedbackMutation.mutate({ helpful: true })
    } else {
      setShowReasons(true)
    }
  }

  const handleReason = (reason: string) => {
    feedbackMutation.mutate({ helpful: false, reason_code: reason })
  }

  // 重新生成产生新版本时重置反馈与确认状态
  useEffect(() => {
    setFeedbackDone(false)
    setShowReasons(false)
    setAcknowledged(false)
  }, [analysis?.id])

  if (!dreamId) {
    return (
      <div className="bg-surface-light py-10 md:py-16">
        <div className="container-page max-w-2xl mx-auto">
          <div className="card p-8 sm:p-10 text-center">
            <p className="text-ink mb-4">{t('analysis.notFound')}</p>
            <Link to="/app" className="btn btn-primary">
              {t('analysis.backToDreams')}
            </Link>
          </div>
        </div>
      </div>
    )
  }

  /** 危机转介卡片：复用 record.saved.crisisCard 文案；referrals 缺失时静默降级 */
  const renderCrisisCard = () => {
    const data = referralsQuery.data
    const careKey =
      data?.flag_type ??
      payload?.safety.flag_type ??
      (payload?.safety.flag && payload.safety.flag !== 'none'
        ? payload.safety.flag
        : 'distress')
    return (
      <section className="rounded border border-error/20 bg-error/5 p-5" aria-live="polite">
        <h2 className="font-semibold text-ink mb-1">{t('record.saved.crisisCard.title')}</h2>
        <p className="text-sm text-ink mb-3">
          {data
            ? t(`record.saved.crisisCard.care.${data.flag_type}`)
            : t(`record.saved.crisisCard.care.${careKey}`)}
        </p>

        {data && data.referrals.length > 0 && (
          <ul className="mb-3 space-y-2">
            {data.referrals.map((referral) => (
              <li key={`${referral.name}-${referral.url}`} className="text-sm">
                <a href={referral.url} target="_blank" rel="noreferrer" className="font-medium">
                  {referral.name}
                </a>
                <span className="text-ink-light">
                  {' · '}
                  {referral.contact}
                </span>
              </li>
            ))}
          </ul>
        )}

        {(!data || data.referrals.length === 0) && (
          <p className="text-sm text-ink-light mb-3">{t('record.saved.crisisCard.emergencyLine')}</p>
        )}

        {data && (
          <button
            type="button"
            onClick={() => ackMutation.mutate(data.event_id)}
            disabled={acknowledged || ackMutation.isPending}
            className="btn btn-primary"
          >
            {acknowledged
              ? t('record.saved.crisisCard.acknowledged')
              : t('record.saved.crisisCard.gotIt')}
          </button>
        )}
      </section>
    )
  }

  /** ready 视图：双轨分区渲染 + 反馈 + 免责声明 + 重新生成 */
  const renderReady = () => {
    if (!analysis || !payload) return null
    const lensGroups = TRACK_ORDER.map((trackId) => ({
      track: trackId,
      items: payload.lenses.filter((lens) => lens.track === trackId),
    })).filter((group) => group.items.length > 0)
    const fortune = payload.fortune_hint

    return (
      <div className="space-y-6">
        {/* 危机卡片（safety 命中时优先展示） */}
        {safetyFlag !== 'none' && renderCrisisCard()}

        {/* 内容语言 ≠ 当前 UI 语言：提示并可用当前语言重新生成（版本快照语言） */}
        {analysis.language !== contentLanguage() && (
          <section className="flex flex-wrap items-center justify-between gap-3 rounded border border-primary-200 bg-primary-50 p-4">
            <p className="text-sm text-ink">{t('analysis.languageMismatch')}</p>
            <button
              type="button"
              onClick={handleRegenerate}
              disabled={regenerateMutation.isPending}
              className="btn btn-primary"
            >
              {regenerateMutation.isPending
                ? t('analysis.regenerating')
                : t('analysis.regenerateInLanguage')}
            </button>
          </section>
        )}

        {/* 内容过时：解读落库后正文/片段被编辑过，建议用最新内容重新生成 */}
        {analysis.is_stale && (
          <section className="flex flex-wrap items-center justify-between gap-3 rounded border border-primary-200 bg-primary-50 p-4">
            <p className="text-sm text-ink">{t('analysis.stale')}</p>
            <button
              type="button"
              onClick={handleRegenerate}
              disabled={regenerateMutation.isPending}
              className="btn btn-primary"
            >
              {regenerateMutation.isPending
                ? t('analysis.regenerating')
                : t('analysis.regenerate')}
            </button>
          </section>
        )}

        {/* 主题 */}
        {payload.themes.length > 0 && (
          <Section title={t('analysis.themes.title')}>
            <ul className="space-y-4">
              {payload.themes.map((theme) => (
                <li key={theme.name}>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-medium text-ink">{theme.name}</span>
                    <span className="rounded-full bg-primary-50 px-2.5 py-0.5 text-xs text-primary-700">
                      {t(`analysis.themes.weight.${theme.weight}`)}
                    </span>
                  </div>
                  <p className="text-sm text-ink-light">{theme.summary}</p>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {/* 视角（按轨道分区：心理学在前，象征命理随后，与默认视角集一致） */}
        {lensGroups.map((group) => (
          <Section key={group.track} title={t(`analysis.lenses.tracks.${group.track}`)}>
            <div className="space-y-4">
              {group.items.map((lens) => (
                <article key={lens.lens_id} className="rounded-lg border border-surface-dark p-4">
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <h3 className="font-medium text-ink">
                      {t(`analysis.lenses.${lens.lens_id}.label`)}
                    </h3>
                    <span
                      className={
                        lens.confidence === 'high'
                          ? 'rounded-full bg-primary-50 px-2.5 py-0.5 text-xs text-primary-700'
                          : lens.confidence === 'low'
                            ? 'rounded-full bg-surface-dark px-2.5 py-0.5 text-xs text-ink-light'
                            : 'rounded-full bg-secondary-50 px-2.5 py-0.5 text-xs text-secondary-700'
                      }
                    >
                      {lens.confidence === 'low'
                        ? t('analysis.lenses.confidence.low')
                        : lens.confidence === 'high'
                          ? t('analysis.lenses.confidence.high')
                          : t('analysis.lenses.confidence.medium')}
                    </span>
                  </div>
                  <p className="text-sm text-ink mb-2">{lens.hypothesis}</p>
                  {(lens.evidence ?? []).length > 0 && (
                    <ul className="mb-2 space-y-1">
                      {(lens.evidence ?? []).map((item, i) => (
                        <li key={`${i}-${item}`} className="flex gap-2 text-sm text-ink-light">
                          <span aria-hidden>·</span>
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  {(lens.sources ?? []).length > 0 && (
                    <ul className="space-y-1">
                      {(lens.sources ?? []).map((source) => (
                        <li key={source.title} className="text-xs text-ink-light">
                          {t('analysis.lenses.source')}: {source.title} — {source.note}
                        </li>
                      ))}
                    </ul>
                  )}
                </article>
              ))}
            </div>
          </Section>
        ))}

        {/* 符号 */}
        {payload.symbols.length > 0 && (
          <Section title={t('analysis.symbols.title')}>
            <ul className="space-y-4">
              {payload.symbols.map((symbol) => (
                <li key={symbol.name}>
                  <h3 className="font-medium text-ink mb-1">{symbol.name}</h3>
                  {symbol.personal_meaning && (
                    <p className="text-sm text-ink">
                      <span className="text-ink-light">{t('analysis.symbols.personal')}: </span>
                      {symbol.personal_meaning}
                    </p>
                  )}
                  {symbol.cultural_meaning && (
                    <p className="text-sm text-ink">
                      <span className="text-ink-light">{t('analysis.symbols.cultural')}: </span>
                      {symbol.cultural_meaning}
                    </p>
                  )}
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-ink-light">{t('analysis.symbols.sourceNote')}</p>
          </Section>
        )}

        {/* 运势提示（safety 裁剪后可为 null） */}
        {fortune && fortune.aspects.length > 0 && (
          <Section title={t('analysis.fortune.title')}>
            <ul className="space-y-4">
              {fortune.aspects.map((aspect) => (
                <li key={aspect.area}>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-medium text-ink">
                      {t(`analysis.fortune.areas.${aspect.area}`)}
                    </span>
                    <span
                      className={
                        fortune.tone === 'caution'
                          ? 'rounded-full bg-error-light px-2.5 py-0.5 text-xs text-error-dark'
                          : 'rounded-full bg-secondary-50 px-2.5 py-0.5 text-xs text-secondary-700'
                      }
                    >
                      {t(`analysis.fortune.tone.${fortune.tone}`)}
                    </span>
                  </div>
                  <p className="text-sm text-ink-light">{aspect.hint}</p>
                  <p className="mt-0.5 text-xs text-ink-light">
                    {t('analysis.fortune.timeframe')}: {aspect.timeframe}
                  </p>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {/* 现实生活关联 */}
        {payload.links_to_waking_life.length > 0 && (
          <Section title={t('analysis.wakingLife.title')}>
            <ul className="space-y-3">
              {payload.links_to_waking_life.map((item) => (
                <li key={item.anchor} className="text-sm">
                  <span className="text-ink">{item.anchor}</span>
                  <span className="text-ink-light"> → {item.link}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {/* 反思问题 */}
        {payload.questions.length > 0 && (
          <Section title={t('analysis.questions.title')}>
            <ul className="space-y-2">
              {payload.questions.map((question, i) => (
                <li key={`${i}-${question}`} className="flex gap-2 text-sm text-ink">
                  <span aria-hidden>?</span>
                  <span>{question}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {/* 多轮追问（A2）：SSE 流式聊天 */}
        <FollowUpChat
          analysisId={analysis.id}
          onSafetyBlocked={() => setFollowUpSafetyBlocked(true)}
        />

        {/* 追问命中 L2：危机转介卡片（解读未命中 flag 时在此渲染） */}
        {followUpSafetyBlocked && safetyFlag === 'none' && renderCrisisCard()}

        {/* 满意度反馈 */}
        <Section title={t('analysis.feedback.title')}>
          {feedbackDone ? (
            <p className="text-sm text-ink-light">{t('analysis.feedback.thanks')}</p>
          ) : showReasons ? (
            <div>
              <p className="text-sm text-ink-light mb-3">{t('analysis.feedback.reasonTitle')}</p>
              <div className="flex flex-wrap gap-2">
                {FEEDBACK_REASONS.map((reason) => (
                  <button
                    key={reason}
                    type="button"
                    disabled={feedbackMutation.isPending}
                    onClick={() => handleReason(reason)}
                    className="rounded-full border border-surface-dark px-3 py-1.5 text-sm text-ink hover:bg-surface-dark disabled:opacity-50"
                  >
                    {t(`analysis.feedback.reasons.${reason}`)}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="flex flex-col gap-3 sm:flex-row">
              <button
                type="button"
                disabled={feedbackMutation.isPending}
                onClick={() => handleFeedback(true)}
                className="btn btn-primary w-full sm:w-auto"
              >
                {t('analysis.feedback.yes')}
              </button>
              <button
                type="button"
                disabled={feedbackMutation.isPending}
                onClick={() => handleFeedback(false)}
                className="btn btn-secondary w-full sm:w-auto"
              >
                {t('analysis.feedback.no')}
              </button>
            </div>
          )}
        </Section>

        {/* 免责声明（服务端注入，原样展示）+ 版本信息 + 重新生成 */}
        <footer className="card p-4 sm:p-6">
          <h2 className="text-sm font-semibold text-ink mb-2">{t('analysis.disclaimerTitle')}</h2>
          <p className="text-sm text-ink-light mb-3">{t('analysis.disclaimer')}</p>
          <p className="text-xs text-ink-light mb-4">
            {t('analysis.versionBadge', { version: analysis.version })}
            {analysis.model_used
              ? ` · ${t('analysis.footer.model', { model: analysis.model_used })}`
              : ''}
          </p>
          {actionError && <p className="mb-3 text-sm text-error-dark">{actionError}</p>}
          <button
            type="button"
            onClick={handleRegenerate}
            disabled={regenerateMutation.isPending}
            className="btn btn-secondary"
          >
            {regenerateMutation.isPending ? t('analysis.regenerating') : t('analysis.regenerate')}
          </button>
        </footer>
      </div>
    )
  }

  const queryError = analysisQuery.error
  const isDreamNotFound =
    queryError instanceof ApiError &&
    queryError.status === 404 &&
    queryError.detail === 'dream_not_found'
  const isQuota = queryError instanceof ApiError && queryError.status === 429

  /** pending 处理中卡片（自动轮询，超时后提供手动刷新） */
  const renderProcessing = () => (
    <div className="card p-8 sm:p-10 text-center" aria-live="polite">
      <h2 className="text-lg font-semibold text-ink mb-2">{t('analysis.processing.title')}</h2>
      <p className="text-ink-light mb-2">{t('analysis.processing.description')}</p>
      {pollTimedOut && (
        <>
          <p className="mb-4 text-ink-light">{t('analysis.processing.timedOut')}</p>
          <button
            type="button"
            onClick={() => void analysisQuery.refetch()}
            className="btn btn-secondary"
          >
            {t('analysis.processing.refresh')}
          </button>
        </>
      )}
    </div>
  )

  return (
    <div className="bg-surface-light py-10 md:py-16">
      <div className="container-page">
        <div className="max-w-2xl mx-auto">
          <Link to="/app" className="text-sm text-primary-600 hover:underline">
            ← {t('analysis.backToDreams')}
          </Link>
          <h1 className="mt-3 mb-1 text-2xl font-bold text-ink">{t('analysis.title')}</h1>
          {dreamQuery.data && (
            <p className="mb-6 text-ink-light">
              {dreamQuery.data.title ?? t('analysis.untitledDream')}
            </p>
          )}

          {/* 初始加载（首次查询 / 自动发起中） */}
          {analysisQuery.isPending && renderProcessing()}

          {/* 查询失败：梦境不存在 / 配额用尽 / 其他 */}
          {analysisQuery.isError && (
            <div className="card p-8 sm:p-10 text-center">
              <p className="mb-4 text-ink">
                {isDreamNotFound
                  ? t('analysis.notFound')
                  : isQuota
                    ? t('analysis.errors.quota')
                    : t('analysis.errors.generic')}
              </p>
              {isDreamNotFound ? (
                <Link to="/app" className="btn btn-primary">
                  {t('analysis.backToDreams')}
                </Link>
              ) : (
                !isQuota && (
                  <button
                    type="button"
                    onClick={() => void analysisQuery.refetch()}
                    className="btn btn-secondary"
                  >
                    {t('dashboard.retry')}
                  </button>
                )
              )}
            </div>
          )}

          {/* pending：轮询中 */}
          {analysis && status === 'pending' && renderProcessing()}

          {/* failed：失败说明 + 重试入口（走 create：failed 态 regenerate 会 409） */}
          {analysis && status === 'failed' && (
            <div className="card p-8 sm:p-10 text-center">
              <h2 className="mb-2 text-lg font-semibold text-ink">{t('analysis.failed.title')}</h2>
              <p className="mb-4 text-ink-light">{t('analysis.failed.description')}</p>
              {actionError && <p className="mb-4 text-sm text-error-dark">{actionError}</p>}
              <button
                type="button"
                onClick={handleRetryFromFailed}
                disabled={retryCreateMutation.isPending}
                className="btn btn-primary"
              >
                {retryCreateMutation.isPending
                  ? t('analysis.regenerating')
                  : t('analysis.failed.retry')}
              </button>
            </div>
          )}

          {/* ready：解读正文 */}
          {analysis && status === 'ready' && renderReady()}
        </div>
      </div>
    </div>
  )
}
