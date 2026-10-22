/**
 * 梦境社区页（/app/community，里程碑 7）：
 * - 信息流：latest / most_liked / favorites 三个 tab + 关键词过滤 + 分页；
 * - 卡片互动：共鸣（点赞）、收藏 toggle，点卡片打开详情；
 * - 详情模态：评论列表 + 发表评论（AI 审核，pending_review 时提示暂不公开）；
 * - 举报模态：卡片或评论，6 个原因码 + 补充说明（409 去重提示）；
 * - 设置模态：全局默认可见性 + 匿名标识展示。
 * 遵循文档「一、6」：卡片只含脱敏摘要与匿名标识，不展示原文、解读全文与账号信息。
 * 偏差说明：详情模态额外返回完整脱敏正文（content_blurred，PII 掩码不截断），
 * 用于完整阅读他人梦境原文；信息流列表仍只带摘要，卡片轻量原则不变。
 */
import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import {
  createCommunityComment,
  getCommunityCard,
  getCommunityFeed,
  getCommunitySettings,
  submitCommunityReport,
  toggleCommunityFavorite,
  toggleCommunityLike,
  updateCommunitySettings,
} from '@/lib/api'
import { formatDateTime } from '@/lib/datetime'
import { EMOTIONS, REPORT_REASON_CODES } from '@/types'
import type {
  CommunityCard,
  CommunityFeedTab,
  ReportReasonCode,
} from '@/types'

/** 信息流分页参数（服务端 page_size 上限 50） */
const FEED_PAGE_SIZE = 20

/**
 * 匿名标识本地化：后端存英文稳定标识 "Anonymous Dreamer #NNNN"（用于唯一性校验与 30 天
 * 轮换），仅前缀随 UI 语言翻译、编号保持不变；无 "#" 时原样返回（防御异常值）。
 */
function localizeAlias(alias: string, t: TFunction): string {
  const number = alias.includes('#') ? alias.slice(alias.indexOf('#') + 1) : ''
  return number ? t('community.alias', { number }) : alias
}

/** 把互动结果增量写回所有 feed 缓存页（避免整页重拉触发额外埋点） */
function patchFeedCard(
  queryClient: ReturnType<typeof useQueryClient>,
  dreamId: string,
  patch: Partial<CommunityCard>,
) {
  queryClient.setQueriesData<{ items: CommunityCard[] }>(
    { queryKey: ['community', 'feed'] },
    (prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((card) =>
              card.id === dreamId ? { ...card, ...patch } : card,
            ),
          }
        : prev,
  )
}

/** 简易模态：黑色遮罩 + 居中卡片；Esc 关闭 */
function Modal({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: React.ReactNode
}) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <button
        type="button"
        aria-label="Close"
        onClick={onClose}
        className="absolute inset-0 bg-black/50"
      />
      <div className="relative w-full max-w-lg card bg-white p-4 sm:p-6 max-h-[85vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-4 mb-4">
          <h2 className="text-lg font-semibold text-ink">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-11 w-11 -mr-3 -mt-2 items-center justify-center text-xl leading-none text-ink-light hover:text-ink"
            aria-label="Close"
          >
            ×
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

/** 举报目标：卡片或评论（评论需同时带其所属卡片 id） */
interface ReportTarget {
  targetType: 'dream' | 'comment'
  dreamId: string
  commentId?: string
}

/** 单条社区卡片：匿名标识 + 脱敏摘要 + 情绪/标签 + 共鸣数 + 互动栏 */
function CommunityCardView({
  card,
  likePending,
  favoritePending,
  onOpen,
  onLike,
  onFavorite,
  onReport,
}: {
  card: CommunityCard
  likePending: boolean
  favoritePending: boolean
  onOpen: (card: CommunityCard) => void
  onLike: (card: CommunityCard) => void
  onFavorite: (card: CommunityCard) => void
  onReport: (card: CommunityCard) => void
}) {
  const { t } = useTranslation()
  const emotionLabel = (EMOTIONS as readonly string[]).includes(card.emotion_primary)
    ? t(`record.emotions.${card.emotion_primary}`)
    : card.emotion_primary

  return (
    <article className="card p-4 sm:p-6">
      {/* 头部：匿名标识 + 时间 */}
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <p className="text-sm font-medium text-ink">{localizeAlias(card.author_alias, t)}</p>
          <p className="text-xs text-ink-light">{formatDateTime(card.created_at)}</p>
        </div>
        <button
          type="button"
          onClick={() => onReport(card)}
          className="text-xs text-ink-light hover:text-error-dark underline"
        >
          {t('community.card.report')}
        </button>
      </div>

      {/* 卡片主体可点击打开详情 */}
      <button type="button" onClick={() => onOpen(card)} className="block w-full text-left">
        {card.title && <h3 className="font-semibold text-ink mb-1">{card.title}</h3>}
        <p className="text-ink whitespace-pre-line mb-3">{card.summary_blurred}</p>
      </button>

      {/* 情绪 + 强度 */}
      <div className="flex items-center gap-2 mb-3">
        <span className="text-sm text-ink-light">{emotionLabel}</span>
        <span className="flex gap-1" aria-label={`${card.emotion_intensity}/5`}>
          {[1, 2, 3, 4, 5].map((dot) => (
            <span
              key={dot}
              className={
                dot <= card.emotion_intensity
                  ? 'h-2 w-2 rounded-full bg-primary-500'
                  : 'h-2 w-2 rounded-full bg-primary-100'
              }
            />
          ))}
        </span>
      </div>

      {/* 同情绪共鸣数（文档「一、6」：让用户感到不孤单，不做攀比排序） */}
      <p className="text-sm text-secondary-700 mb-3">
        {t('community.card.resonance', { count: card.resonance_count })}
      </p>

      {/* 话题标签胶囊（点击按关键词过滤信息流） */}
      {card.tags.length > 0 && (
        <div className="flex flex-wrap gap-2 mb-4">
          {card.tags.map((tag) => (
            <span
              key={tag}
              className="rounded-full bg-primary-50 px-3 py-1 text-xs text-primary-700"
            >
              {t(`tags.preset.${tag}`, { defaultValue: tag })}
            </span>
          ))}
        </div>
      )}

      {/* 互动栏 */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-3 border-t border-surface-dark">
        <button
          type="button"
          onClick={() => onLike(card)}
          disabled={likePending}
          className={
            likePending
              ? 'text-sm text-ink-light disabled:opacity-50'
              : card.liked_by_me
                ? 'text-sm text-primary-600 font-medium'
                : 'text-sm text-ink-light hover:text-primary-600'
          }
          aria-pressed={card.liked_by_me}
        >
          ♥ {t(card.liked_by_me ? 'community.card.liked' : 'community.card.like')} ·{' '}
          {card.like_count}
        </button>
        <button
          type="button"
          onClick={() => onFavorite(card)}
          disabled={favoritePending}
          className={
            favoritePending
              ? 'text-sm text-ink-light disabled:opacity-50'
              : card.favorited_by_me
                ? 'text-sm text-primary-600 font-medium'
                : 'text-sm text-ink-light hover:text-primary-600'
          }
          aria-pressed={card.favorited_by_me}
        >
          ☆ {t(card.favorited_by_me ? 'community.card.favorited' : 'community.card.favorite')} ·{' '}
          {card.favorite_count}
        </button>
        <button
          type="button"
          onClick={() => onOpen(card)}
          className="text-sm text-ink-light hover:text-primary-600"
        >
          💬 {t('community.card.comments')} · {card.comment_count}
        </button>
      </div>
    </article>
  )
}

/** 卡片详情模态：卡片全信息 + 评论列表 + 发表评论 + 评论举报入口 */
function CardDetailModal({
  card,
  onClose,
  onReport,
}: {
  card: CommunityCard
  onClose: () => void
  onReport: (target: ReportTarget) => void
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [commentText, setCommentText] = useState('')
  const [commentNotice, setCommentNotice] = useState<string | null>(null)
  const [commentError, setCommentError] = useState(false)

  const detailQuery = useQuery({
    queryKey: ['community', 'card', card.id],
    queryFn: () => getCommunityCard(card.id),
  })

  // 发表评论：命中审核 → pending_review，仅提示不公开；成功后刷新详情与 feed 计数
  const commentMutation = useMutation({
    mutationFn: (content: string) => createCommunityComment(card.id, content),
    onSuccess: (res) => {
      setCommentText('')
      setCommentNotice(
        res.status === 'pending_review' ? t('community.detail.commentPendingNotice') : null,
      )
      setCommentError(false)
      void queryClient.invalidateQueries({ queryKey: ['community', 'card', card.id] })
      patchFeedCard(queryClient, card.id, { comment_count: detailQuery.data?.comment_count ?? card.comment_count + 1 })
    },
    onError: () => setCommentError(true),
  })

  const detail = detailQuery.data

  return (
    <Modal title={t('community.title')} onClose={onClose}>
      {detail && (
        <>
          <p className="text-sm text-ink-light mb-1">
            {localizeAlias(detail.author_alias, t)} · {formatDateTime(detail.created_at)}
          </p>
          {detail.title && <h3 className="font-semibold text-ink mb-2">{detail.title}</h3>}
          {/* 完整脱敏正文（PII 掩码、不截断）；异常为空时回退摘要，保证始终有内容可读 */}
          <p className="text-ink whitespace-pre-line mb-3">
            {detail.content_blurred || detail.summary_blurred}
          </p>
          <p className="text-sm text-secondary-700 mb-4">
            {t('community.card.resonance', { count: detail.resonance_count })}
          </p>
        </>
      )}

      <h3 className="text-sm font-semibold text-ink mb-3">
        {t('community.detail.commentsTitle', {
          count: detail?.comments.length ?? card.comment_count,
        })}
      </h3>

      {/* 评论列表（仅 normal 状态由服务端返回） */}
      {detailQuery.isPending && (
        <p className="text-sm text-ink-light mb-4">{t('community.loading')}</p>
      )}
      {detailQuery.isError && (
        <p className="text-sm text-error-dark mb-4">{t('community.detail.commentsFailed')}</p>
      )}
      {detail && detail.comments.length === 0 && (
        <p className="text-sm text-ink-light mb-4">{t('community.detail.commentEmpty')}</p>
      )}
      {detail && detail.comments.length > 0 && (
        <ul className="space-y-3 mb-4">
          {detail.comments.map((comment) => (
            <li key={comment.id} className="bg-surface-light rounded p-3">
              <div className="flex items-start justify-between gap-3">
                <p className="text-xs text-ink-light mb-1">
                  {localizeAlias(comment.author_alias, t)} · {formatDateTime(comment.created_at)}
                </p>
                <button
                  type="button"
                  onClick={() => onReport({ targetType: 'comment', dreamId: card.id, commentId: comment.id })}
                  className="text-xs text-ink-light hover:text-error-dark underline shrink-0"
                >
                  {t('community.detail.reportComment')}
                </button>
              </div>
              <p className="text-sm text-ink whitespace-pre-line">{comment.content}</p>
            </li>
          ))}
        </ul>
      )}

      {/* 发表评论 */}
      {commentNotice && (
        <p className="text-sm text-secondary-700 bg-secondary-50 rounded p-3 mb-3">
          {commentNotice}
        </p>
      )}
      {commentError && (
        <p className="text-sm text-error-dark mb-3">{t('community.detail.commentFailed')}</p>
      )}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <textarea
          value={commentText}
          onChange={(e) => setCommentText(e.target.value)}
          placeholder={t('community.detail.commentPlaceholder')}
          rows={2}
          maxLength={1000}
          className="flex-1 border border-surface-dark rounded p-2 text-base text-ink placeholder:text-ink-light focus:outline-none focus:ring-2 focus:ring-primary-300 sm:text-sm"
        />
        <button
          type="button"
          onClick={() => {
            if (commentText.trim()) commentMutation.mutate(commentText.trim())
          }}
          disabled={!commentText.trim() || commentMutation.isPending}
          className="btn btn-primary !py-2 !px-4 text-sm w-full sm:w-auto"
        >
          {commentMutation.isPending
            ? t('community.detail.commentSubmitting')
            : t('community.detail.commentSubmit')}
        </button>
      </div>
    </Modal>
  )
}

/** 举报模态：原因码单选 + 补充说明；409 去重与成功态就地提示 */
function ReportModal({ target, onClose }: { target: ReportTarget; onClose: () => void }) {
  const { t } = useTranslation()
  const [reasonCode, setReasonCode] = useState<ReportReasonCode>('spam')
  const [reasonDetail, setReasonDetail] = useState('')
  const [succeeded, setSucceeded] = useState(false)
  const [errorKey, setErrorKey] = useState<string | null>(null)

  const reportMutation = useMutation({
    mutationFn: () =>
      submitCommunityReport({
        target_type: target.targetType,
        dream_id: target.dreamId,
        comment_id: target.commentId ?? null,
        reason_code: reasonCode,
        reason_detail: reasonDetail.trim() ? reasonDetail.trim() : null,
      }),
    onSuccess: () => setSucceeded(true),
    onError: (err) => {
      const status = (err as { status?: number }).status
      setErrorKey(status === 409 ? 'community.report.duplicate' : 'community.report.failed')
    },
  })

  return (
    <Modal
      title={t('community.report.title', {
        target: t(
          target.targetType === 'comment'
            ? 'community.report.targetComment'
            : 'community.report.targetCard',
        ),
      })}
      onClose={onClose}
    >
      {succeeded ? (
        <div className="text-center py-4">
          <p className="text-ink mb-4">{t('community.report.success')}</p>
          <button type="button" onClick={onClose} className="btn btn-primary">
            {t('community.detail.close')}
          </button>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            setErrorKey(null)
            reportMutation.mutate()
          }}
          className="space-y-4"
        >
          <fieldset>
            <legend className="text-sm font-medium text-ink mb-2">
              {t('community.report.reasonLabel')}
            </legend>
            <div className="space-y-2">
              {REPORT_REASON_CODES.map((code) => (
                <label key={code} className="flex items-center gap-2 text-sm text-ink">
                  <input
                    type="radio"
                    name="reason_code"
                    value={code}
                    checked={reasonCode === code}
                    onChange={() => setReasonCode(code)}
                  />
                  {t(`community.report.reasons.${code}`)}
                </label>
              ))}
            </div>
          </fieldset>

          <div>
            <label htmlFor="report-detail" className="block text-sm font-medium text-ink mb-1">
              {t('community.report.detailLabel')}
            </label>
            <textarea
              id="report-detail"
              value={reasonDetail}
              onChange={(e) => setReasonDetail(e.target.value)}
              placeholder={t('community.report.detailPlaceholder')}
              rows={3}
              maxLength={2000}
              className="w-full border border-surface-dark rounded p-2 text-base text-ink placeholder:text-ink-light focus:outline-none focus:ring-2 focus:ring-primary-300 sm:text-sm"
            />
          </div>

          {errorKey && <p className="text-sm text-error-dark">{t(errorKey)}</p>}

          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <button type="button" onClick={onClose} className="btn btn-secondary w-full sm:w-auto">
              {t('community.report.cancel')}
            </button>
            <button type="submit" disabled={reportMutation.isPending} className="btn btn-primary w-full sm:w-auto">
              {reportMutation.isPending
                ? t('community.report.submitting')
                : t('community.report.submit')}
            </button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/** 设置模态：全局默认可见性 + 匿名标识（只读展示） */
function SettingsModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [defaultPublic, setDefaultPublic] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [saved, setSaved] = useState(false)
  const [failed, setFailed] = useState(false)

  const settingsQuery = useQuery({
    queryKey: ['community', 'settings'],
    queryFn: getCommunitySettings,
  })

  // 拉到设置后同步本地表单状态（只初始化一次，避免覆盖编辑中内容）
  useEffect(() => {
    if (settingsQuery.data && !loaded) {
      setDefaultPublic(settingsQuery.data.community_default_public)
      setLoaded(true)
    }
  }, [settingsQuery.data, loaded])

  const saveMutation = useMutation({
    mutationFn: () =>
      updateCommunitySettings({
        community_default_public: defaultPublic,
      }),
    onSuccess: () => {
      setSaved(true)
      setFailed(false)
      void queryClient.invalidateQueries({ queryKey: ['community', 'settings'] })
      // 关闭公开默认会下架历史公开卡片，同步刷新 Dashboard 列表
      void queryClient.invalidateQueries({ queryKey: ['dreams'] })
    },
    onError: () => {
      setSaved(false)
      setFailed(true)
    },
  })

  return (
    <Modal title={t('community.settingsPanel.title')} onClose={onClose}>
      {settingsQuery.isPending && <p className="text-sm text-ink-light">{t('community.loading')}</p>}
      {settingsQuery.data && (
        <div className="space-y-5">
          {/* 全局默认可见性 toggle */}
          <div>
            <label className="flex items-center gap-2 text-sm font-medium text-ink">
              <input
                type="checkbox"
                checked={defaultPublic}
                onChange={(e) => {
                  setDefaultPublic(e.target.checked)
                  setSaved(false)
                }}
              />
              {t('community.settingsPanel.defaultPublic')}
            </label>
            <p className="text-xs text-ink-light mt-1">
              {t(
                defaultPublic
                  ? 'community.settingsPanel.defaultPublicNoteOn'
                  : 'community.settingsPanel.defaultPublicNoteOff',
              )}
            </p>
          </div>

          {/* 匿名标识（只读） */}
          <div>
            <p className="text-sm font-medium text-ink">{t('community.settingsPanel.anonymousAlias')}</p>
            <p className="text-sm text-primary-600 font-medium">
              {localizeAlias(settingsQuery.data.anonymous_alias, t)}
            </p>
            <p className="text-xs text-ink-light mt-1">
              {t('community.settingsPanel.aliasRotates')}
            </p>
          </div>

          {saved && <p className="text-sm text-secondary-700">{t('community.settingsPanel.saved')}</p>}
          {failed && <p className="text-sm text-error-dark">{t('community.settingsPanel.failed')}</p>}

          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <button type="button" onClick={onClose} className="btn btn-secondary w-full sm:w-auto">
              {t('community.settingsPanel.close')}
            </button>
            <button
              type="button"
              onClick={() => saveMutation.mutate()}
              disabled={saveMutation.isPending}
              className="btn btn-primary w-full sm:w-auto"
            >
              {saveMutation.isPending
                ? t('community.settingsPanel.saving')
                : t('community.settingsPanel.save')}
            </button>
          </div>
        </div>
      )}
    </Modal>
  )
}

export default function Community() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()

  const [tab, setTab] = useState<CommunityFeedTab>('latest')
  const [page, setPage] = useState(1)
  const [tag, setTag] = useState<string | null>(null)
  const [detailCard, setDetailCard] = useState<CommunityCard | null>(null)
  const [reportTarget, setReportTarget] = useState<ReportTarget | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)

  const feedQuery = useQuery({
    queryKey: ['community', 'feed', { tab, page, tag }],
    queryFn: () =>
      getCommunityFeed({ tab, page, pageSize: FEED_PAGE_SIZE, tag: tag ?? undefined }),
  })

  // 共鸣/收藏 toggle：用响应增量更新缓存，不整页重拉（feed 接口带 view 埋点副作用）
  const likeMutation = useMutation({
    mutationFn: toggleCommunityLike,
    onSuccess: (res, dreamId) =>
      patchFeedCard(queryClient, dreamId, { liked_by_me: res.liked, like_count: res.count }),
  })
  const favoriteMutation = useMutation({
    mutationFn: toggleCommunityFavorite,
    onSuccess: (res, dreamId) =>
      patchFeedCard(queryClient, dreamId, { favorited_by_me: res.liked, favorite_count: res.count }),
  })

  const feed = feedQuery.data
  const items = feed?.items ?? []
  const totalPages = feed ? Math.max(1, Math.ceil(feed.total / feed.page_size)) : 1

  const switchTab = (next: CommunityFeedTab) => {
    setTab(next)
    setPage(1)
  }

  return (
    <div className="bg-surface-light py-10 md:py-16">
      <div className="container-page">
        <div className="max-w-2xl mx-auto">
          {/* 顶部：标题 + 设置入口 */}
          <div className="flex flex-wrap items-start justify-between gap-4 mb-8">
            <div>
              <h1 className="text-2xl font-bold text-ink mb-1">{t('community.title')}</h1>
              <p className="text-ink-light">{t('community.subtitle')}</p>
            </div>
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="btn btn-secondary"
            >
              {t('community.settings')}
            </button>
          </div>

          {/* Tabs：latest / most_liked / favorites */}
          <div className="flex gap-2 mb-4">
            {(
              [
                ['latest', 'community.tabs.latest'],
                ['most_liked', 'community.tabs.mostLiked'],
                ['favorites', 'community.tabs.favorites'],
              ] as const
            ).map(([value, key]) => (
              <button
                key={value}
                type="button"
                onClick={() => switchTab(value)}
                className={
                  tab === value
                    ? 'px-4 py-2 rounded text-sm font-medium bg-primary-500 text-white'
                    : 'px-4 py-2 rounded text-sm font-medium bg-white text-ink-light hover:text-primary-500 border border-surface-dark'
                }
              >
                {t(key)}
              </button>
            ))}
          </div>

          {/* 关键词过滤状态 */}
          {tag && (
            <div className="flex items-center gap-3 mb-4 text-sm">
              <span className="text-ink-light">{t('community.tagFilter')}:</span>
              <span className="rounded-full bg-primary-50 px-3 py-1 text-xs text-primary-700">
                {tag}
              </span>
              <button
                type="button"
                onClick={() => {
                  setTag(null)
                  setPage(1)
                }}
                className="text-primary-600 hover:underline"
              >
                {t('community.clearFilter')}
              </button>
            </div>
          )}

          {/* 四态：加载中 */}
          {feedQuery.isPending && (
            <div className="card p-8 sm:p-10 text-center text-ink-light">{t('community.loading')}</div>
          )}

          {/* 四态：加载失败（可重试） */}
          {feedQuery.isError && (
            <div className="card p-8 sm:p-10 text-center">
              <p className="text-ink mb-4">{t('community.listError')}</p>
              <button type="button" onClick={() => void feedQuery.refetch()} className="btn btn-secondary">
                {t('community.retry')}
              </button>
            </div>
          )}

          {/* 四态：空状态 */}
          {feed && items.length === 0 && (
            <div className="card p-8 sm:p-10 text-center text-ink-light">
              {tag
                ? t('community.emptyFiltered')
                : tab === 'favorites'
                  ? t('community.emptyFavorites')
                  : t('community.empty')}
            </div>
          )}

          {/* 卡片列表 */}
          {feed && items.length > 0 && (
            <div className="space-y-4">
              {items.map((card) => (
                <CommunityCardView
                  key={card.id}
                  card={card}
                  likePending={likeMutation.isPending && likeMutation.variables === card.id}
                  favoritePending={favoriteMutation.isPending && favoriteMutation.variables === card.id}
                  onOpen={setDetailCard}
                  onLike={(c) => likeMutation.mutate(c.id)}
                  onFavorite={(c) => favoriteMutation.mutate(c.id)}
                  onReport={(c) => setReportTarget({ targetType: 'dream', dreamId: c.id })}
                />
              ))}
            </div>
          )}

          {/* 分页 */}
          {feed && items.length > 0 && (
            <div className="flex items-center justify-between gap-4 mt-6">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="btn btn-secondary !py-1.5 !px-4 text-sm disabled:opacity-50"
              >
                {t('community.pagination.prev')}
              </button>
              <span className="text-sm text-ink-light">
                {t('community.pagination.status', { page, total: feed.total })}
              </span>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="btn btn-secondary !py-1.5 !px-4 text-sm disabled:opacity-50"
              >
                {t('community.pagination.next')}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* 模态层：详情 / 举报 / 设置（相互独立，可叠加） */}
      {detailCard && (
        <CardDetailModal
          card={detailCard}
          onClose={() => setDetailCard(null)}
          onReport={(target) => setReportTarget(target)}
        />
      )}
      {reportTarget && (
        <ReportModal target={reportTarget} onClose={() => setReportTarget(null)} />
      )}
      {settingsOpen && <SettingsModal onClose={() => setSettingsOpen(false)} />}
    </div>
  )
}
