/**
 * 受保护的仪表盘页（/app）：欢迎语 + 新记录入口 + 最近梦境列表 + 登出。
 * 列表数据来自 GET /api/v1/dreams（TanStack Query，created_at 倒序，首页 20 条）；
 * 删除走确认弹窗 + DELETE /dreams/{id}，成功后失效 ['dreams'] 缓存自动刷新。
 * 进入页面时若尚无 user 信息则静默拉取 /me（access_token 已由登录/验证流程保证）。
 */
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { authApi, deleteAccount, deleteDream, exportAccountData, listDreams, updateDream } from '@/lib/api'
import { formatDateTime } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'
import DreamDetailModal from '@/components/DreamDetailModal'
import EmotionHeatmap from '@/components/EmotionHeatmap'
import ShareModal from '@/components/ShareModal'
import { EMOTIONS } from '@/types'
import type { Dream } from '@/types'

/** 列表分页参数（首页 20 条，服务端 page_size 上限 50） */
const LIST_PAGE = 1
const LIST_PAGE_SIZE = 20

/** 单条梦境卡片：情绪 + 强度、时间、正文、关键词、可见性徽章（可切换）、编辑/删除按钮 */
function DreamCard({
  dream,
  deleting,
  onDelete,
  onView,
  onEdit,
  onShare,
  onToggleVisibility,
}: {
  dream: Dream
  deleting: boolean
  onDelete: (id: string) => void
  onView: (dream: Dream) => void
  onEdit: (dream: Dream) => void
  onShare: (dream: Dream) => void
  onToggleVisibility: (dream: Dream) => void
}) {
  const { t } = useTranslation()
  // 情绪显示名：命中 EMOTIONS 枚举时走 i18n，否则原样展示
  const emotionLabel = (EMOTIONS as readonly string[]).includes(dream.emotion_primary)
    ? t(`record.emotions.${dream.emotion_primary}`)
    : dream.emotion_primary
  const isCommunity = dream.visibility === 'community'

  return (
    <article className="card p-4 sm:p-6">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          {dream.title && <h3 className="font-semibold text-ink mb-1">{dream.title}</h3>}
          <p className="text-sm text-ink-light">
            {formatDateTime(dream.occurred_at)} · {emotionLabel}
          </p>
        </div>
        {/* 可见性徽章：community 用橙色，private 用灰色；高风险梦境强制私有（粘性），不可切换 */}
        {dream.is_high_risk ? (
          <span className="shrink-0 rounded-full bg-surface-dark px-3 py-1 text-xs font-medium text-ink-light">
            {t('dashboard.card.private')}
          </span>
        ) : (
          <button
            type="button"
            onClick={() => onToggleVisibility(dream)}
            title={t(
              isCommunity
                ? 'dashboard.card.makePrivate'
                : 'dashboard.card.makeCommunity',
            )}
            className={
              isCommunity
                ? 'shrink-0 rounded-full bg-secondary-50 px-3 py-1 text-xs font-medium text-secondary-700 hover:bg-secondary-100 transition-colors'
                : 'shrink-0 rounded-full bg-surface-dark px-3 py-1 text-xs font-medium text-ink-light hover:text-ink transition-colors'
            }
          >
            {isCommunity ? t('dashboard.card.community') : t('dashboard.card.private')}
          </button>
        )}
      </div>

      {/* 正文区域可点击：打开详情弹窗完整阅读（与社区卡片一致）。
          正文与片段并存时正文后追加片段计数提示；正文为空时回退展示片段 */}
      {(dream.content.trim() || dream.fragments.length > 0) && (
        <button
          type="button"
          onClick={() => onView(dream)}
          className="block w-full text-left"
        >
          {dream.content.trim() ? (
            <>
              <p className="text-ink whitespace-pre-line line-clamp-3 mb-4">{dream.content}</p>
              {dream.fragments.length > 0 && (
                <p className="text-xs text-ink-light mb-4">
                  {t('dashboard.card.moreFragments', { count: dream.fragments.length })}
                </p>
              )}
            </>
          ) : (
            <ul className="mb-4 space-y-1">
              {dream.fragments.slice(0, 3).map((frag) => (
                <li key={frag.id} className="line-clamp-1 text-ink">
                  {frag.text}
                </li>
              ))}
              {dream.fragments.length > 3 && (
                <li className="text-xs text-ink-light">
                  {t('dashboard.card.moreFragments', { count: dream.fragments.length - 3 })}
                </li>
              )}
            </ul>
          )}
        </button>
      )}

      {/* 情绪强度（5 个圆点 + 数值） */}
      <div className="flex items-center gap-2 mb-4">
        <span className="text-xs text-ink-light">{t('dashboard.card.intensity')}</span>
        <span className="flex gap-1" aria-label={`${dream.emotion_intensity}/5`}>
          {[1, 2, 3, 4, 5].map((dot) => (
            <span
              key={dot}
              className={
                dot <= dream.emotion_intensity
                  ? 'h-2.5 w-2.5 rounded-full bg-primary-500'
                  : 'h-2.5 w-2.5 rounded-full bg-primary-100'
              }
            />
          ))}
        </span>
        <span className="text-xs text-ink-light">{dream.emotion_intensity}/5</span>
      </div>

      {/* 关键词胶囊 */}
      {dream.tags.length > 0 && (
        <div className="flex flex-wrap gap-2 mb-4">
          {dream.tags.map((tag) => (
            <span key={tag} className="rounded-full bg-primary-50 px-3 py-1 text-xs text-primary-700">
              {t(`tags.preset.${tag}`, { defaultValue: tag })}
            </span>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
        <Link
          to={`/app/dreams/${dream.id}/analysis`}
          className="text-sm text-primary-600 hover:underline"
        >
          {t('dashboard.card.analyze')}
        </Link>
        {/* 分享入口（里程碑 8）：高风险梦境不可分享 */}
        {!dream.is_high_risk && (
          <button
            type="button"
            onClick={() => onShare(dream)}
            className="text-sm text-primary-600 hover:underline"
          >
            {t('dashboard.card.share')}
          </button>
        )}
        {/* 编辑：跳转记录向导（?edit=），预填后走 PATCH 保存 */}
        <button
          type="button"
          onClick={() => onEdit(dream)}
          className="text-sm text-primary-600 hover:underline"
        >
          {t('dashboard.card.edit')}
        </button>
        <button
          type="button"
          onClick={() => onDelete(dream.id)}
          disabled={deleting}
          className="text-sm text-error-dark hover:underline disabled:opacity-50"
        >
          {t('dashboard.card.delete')}
        </button>
      </div>
    </article>
  )
}

export default function Dashboard() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const accessToken = useAuthStore((s) => s.accessToken)
  const refreshToken = useAuthStore((s) => s.refreshToken)
  const user = useAuthStore((s) => s.user)
  const setUser = useAuthStore((s) => s.setUser)
  const clear = useAuthStore((s) => s.clear)

  const [loggingOut, setLoggingOut] = useState(false)
  // 当前正在分享的梦境（null = 分享弹窗关闭）
  const [shareDream, setShareDream] = useState<Dream | null>(null)
  // 当前查看全文的梦境（null = 详情弹窗关闭）
  const [detailDream, setDetailDream] = useState<Dream | null>(null)
  // 数据控制（A1）：导出中 / 注销中 + 各自失败标记
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState(false)
  const [deletingAccount, setDeletingAccount] = useState(false)
  const [deleteError, setDeleteError] = useState(false)

  useEffect(() => {
    if (accessToken && !user) {
      authApi
        .me()
        .then(setUser)
        .catch(() => {
          /* 静默失败：欢迎语退化为不含 email */
        })
    }
  }, [accessToken, user, setUser])

  /** 编辑：跳转记录向导（?edit=<id>），复用三步流程预填后走 PATCH 保存 */
  const handleEdit = (dream: Dream) => {
    navigate(`/app/record?edit=${encodeURIComponent(dream.id)}`)
  }

  const handleLogout = async () => {
    setLoggingOut(true)
    try {
      if (refreshToken) await authApi.logout(refreshToken)
    } catch {
      /* 后端登出失败不阻塞本地清理 */
    }
    clear()
    navigate('/login')
  }

  // 最近梦境列表（created_at 倒序，首页 20 条）
  const dreamsQuery = useQuery({
    queryKey: ['dreams', { page: LIST_PAGE, page_size: LIST_PAGE_SIZE }],
    queryFn: () => listDreams(LIST_PAGE, LIST_PAGE_SIZE),
  })

  // 删除梦境：成功后失效 ['dreams'] 缓存，列表自动刷新
  const deleteMutation = useMutation({
    mutationFn: deleteDream,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['dreams'] })
    },
  })

  // 可见性切换（里程碑 7）：PATCH visibility，成功后失效 ['dreams']；后端对高风险静默降级
  const toggleVisibilityMutation = useMutation({
    mutationFn: (dream: Dream) =>
      updateDream(dream.id, {
        visibility: dream.visibility === 'community' ? 'private' : 'community',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['dreams'] })
    },
  })

  /** 删除前弹确认框；确认才发起请求 */
  const handleDelete = (id: string) => {
    if (window.confirm(t('dashboard.card.deleteConfirm'))) {
      deleteMutation.mutate(id)
    }
  }

  /** 可见性切换前弹确认框（双向均有隐私影响） */
  const handleToggleVisibility = (dream: Dream) => {
    const key =
      dream.visibility === 'community'
        ? 'dashboard.card.toggleConfirmPrivate'
        : 'dashboard.card.toggleConfirmCommunity'
    if (window.confirm(t(key))) {
      toggleVisibilityMutation.mutate(dream)
    }
  }

  /** 数据导出（A1）：取 JSON → Blob 触发浏览器下载（服务端写 data_export 事件为权威口径） */
  const handleExport = async () => {
    setExportError(false)
    setExporting(true)
    try {
      const data = await exportAccountData()
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `dream_diary_export_${new Date().toISOString().slice(0, 10)}.json`
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch {
      setExportError(true)
    } finally {
      setExporting(false)
    }
  }

  /**
   * 注销账号（A1）：双重确认（后果说明 → 输入 DELETE）。
   * 成功后服务端已撤销全部会话，客户端清空本地会话并回登录页。
   */
  const handleDeleteAccount = () => {
    setDeleteError(false)
    if (!window.confirm(t('dashboard.account.deleteConfirm'))) return
    const typed = window.prompt(t('dashboard.account.deletePrompt'))
    if (typed !== 'DELETE') return
    setDeletingAccount(true)
    deleteAccount()
      .then(() => {
        clear()
        navigate('/login')
      })
      .catch(() => {
        setDeletingAccount(false)
        setDeleteError(true)
      })
  }

  const dreams = dreamsQuery.data?.items ?? []

  return (
    <div className="bg-surface-light py-10 md:py-16">
      <div className="container-page">
        <div className="max-w-2xl mx-auto">
          {/* 顶部：欢迎语 + 记录入口 */}
          <div className="flex flex-wrap items-start justify-between gap-4 mb-8">
            <div>
              <h1 className="text-2xl font-bold text-ink mb-1">
                {t('dashboard.welcome', { email: (user?.display_name || user?.email) ?? '' })}
              </h1>
              <p className="text-ink-light">{t('dashboard.subtitle')}</p>
            </div>
            <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row">
              <Link to="/app/record" className="btn btn-primary w-full sm:w-auto">
                {t('dashboard.newDream')}
              </Link>
            </div>
          </div>

          {/* 情绪热力图（里程碑 8）：近 3 个月按日聚合，可下钻单日 */}
          <EmotionHeatmap />

          {/* 列表标题 + 数量（复数） */}
          {dreamsQuery.data && (
            <h2 className="text-lg font-semibold text-ink mb-4">
              {t('dashboard.dreamsTitle')}
              <span className="ml-2 text-sm font-normal text-ink-light">
                {t('dashboard.dreamCount', { count: dreamsQuery.data.total })}
              </span>
            </h2>
          )}

          {/* 四态：加载中 */}
          {dreamsQuery.isPending && (
            <div className="card p-8 sm:p-10 text-center text-ink-light">{t('dashboard.loading')}</div>
          )}

          {/* 四态：加载失败（可重试） */}
          {dreamsQuery.isError && (
            <div className="card p-8 sm:p-10 text-center">
              <p className="text-ink mb-4">{t('dashboard.listError')}</p>
              <button type="button" onClick={() => void dreamsQuery.refetch()} className="btn btn-secondary">
                {t('dashboard.retry')}
              </button>
            </div>
          )}

          {/* 四态：空状态（引导首次记录） */}
          {!dreamsQuery.isPending && !dreamsQuery.isError && dreams.length === 0 && (
            <div className="card p-8 sm:p-10 text-center">
              <h3 className="text-lg font-semibold text-ink mb-2">{t('dashboard.empty.title')}</h3>
              <p className="text-ink-light mb-6">{t('dashboard.empty.description')}</p>
              <Link to="/app/record" className="btn btn-primary">
                {t('dashboard.empty.cta')}
              </Link>
            </div>
          )}

          {/* 四态：梦境列表 */}
          {!dreamsQuery.isPending && !dreamsQuery.isError && dreams.length > 0 && (
            <div className="space-y-4">
              {dreams.map((dream) => (
                <DreamCard
                  key={dream.id}
                  dream={dream}
                  deleting={deleteMutation.isPending && deleteMutation.variables === dream.id}
                  onDelete={handleDelete}
                  onView={setDetailDream}
                  onEdit={handleEdit}
                  onShare={setShareDream}
                  onToggleVisibility={handleToggleVisibility}
                />
              ))}
            </div>
          )}

          {/* 数据控制（A1）：导出个人数据 + 注销账号（双重确认） */}
          <div className="card p-4 sm:p-6 mt-10">
            <h2 className="font-semibold text-ink mb-1">{t('dashboard.account.title')}</h2>
            <p className="text-sm text-ink-light mb-4">{t('dashboard.account.description')}</p>
            {exportError && (
              <p className="mb-3 text-sm text-error-dark">{t('dashboard.account.exportFailed')}</p>
            )}
            {deleteError && (
              <p className="mb-3 text-sm text-error-dark">{t('dashboard.account.deleteFailed')}</p>
            )}
            <div className="flex flex-col gap-3 sm:flex-row">
              <button
                type="button"
                onClick={() => void handleExport()}
                disabled={exporting || deletingAccount}
                className="btn btn-secondary w-full sm:w-auto"
              >
                {exporting ? t('dashboard.account.exporting') : t('dashboard.account.export')}
              </button>
              <button
                type="button"
                onClick={handleDeleteAccount}
                disabled={exporting || deletingAccount}
                className="btn border border-error/30 bg-transparent text-error-dark hover:bg-error/5 w-full sm:w-auto"
              >
                {deletingAccount ? t('dashboard.account.deleting') : t('dashboard.account.delete')}
              </button>
            </div>
          </div>

          {/* 登出 */}
          <div className="mt-10 text-center">
            <button type="button" onClick={handleLogout} className="btn btn-secondary" disabled={loggingOut}>
              {loggingOut ? t('dashboard.loggingOut') : t('dashboard.logout')}
            </button>
          </div>

          {/* 查看全文弹窗：完整展示梦境原文（不截断）；编辑入口跳转记录向导 */}
          {detailDream && (
            <DreamDetailModal
              dream={detailDream}
              onClose={() => setDetailDream(null)}
              onEdit={(d) => {
                setDetailDream(null)
                handleEdit(d)
              }}
            />
          )}

          {/* 分享弹窗（里程碑 8） */}
          {shareDream && (
            <ShareModal dream={shareDream} onClose={() => setShareDream(null)} />
          )}
        </div>
      </div>
    </div>
  )
}
