/**
 * 梦境详情弹窗（公共组件）：完整展示梦境原文，不截断。
 * 用于工作台卡片正文区点击与热力图单日下钻的条目点击；
 * 正文与片段并存时两者都展示（正文在前），正文为空时只展示片段记忆。Esc / 遮罩 / 关闭按钮均可关闭。
 * 传入 onEdit 时展示「编辑」按钮（由父组件负责跳转记录向导编辑模式）。
 */
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { formatDateTime } from '@/lib/datetime'
import { EMOTIONS } from '@/types'
import type { Dream } from '@/types'

export default function DreamDetailModal({
  dream,
  onClose,
  onEdit,
}: {
  dream: Dream
  onClose: () => void
  onEdit?: (dream: Dream) => void
}) {
  const { t } = useTranslation()

  // Esc 关闭（与社区详情模态一致）
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  // 情绪显示名：命中 EMOTIONS 枚举时走 i18n，否则原样展示
  const emotionLabel = (EMOTIONS as readonly string[]).includes(dream.emotion_primary)
    ? t(`record.emotions.${dream.emotion_primary}`)
    : dream.emotion_primary
  const content = dream.content.trim()

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label={t('dreamDetail.title')}
    >
      <button
        type="button"
        aria-label="Close"
        onClick={onClose}
        className="absolute inset-0 bg-black/50"
      />
      <div className="relative w-full max-w-lg card bg-white p-4 sm:p-6 max-h-[85vh] overflow-y-auto">
        {/* 头部：标题 + 时间/情绪 + 关闭按钮 */}
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            <h2 className="text-lg font-semibold text-ink mb-1">
              {dream.title || t('dreamDetail.title')}
            </h2>
            <p className="text-sm text-ink-light">
              {formatDateTime(dream.occurred_at)} · {emotionLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-11 w-11 -mr-3 -mt-2 items-center justify-center text-xl leading-none text-ink-light hover:text-ink"
            aria-label={t('dreamDetail.close')}
          >
            ×
          </button>
        </div>

        {/* 完整正文（不截断）；正文与片段并存时两者都展示（正文在前） */}
        {content && (
          <p className="text-ink whitespace-pre-line mb-4">{dream.content}</p>
        )}

        {/* 片段记忆；正文为空时作为主内容，并存时在正文后追加 */}
        {dream.fragments.length > 0 && (
          <div className="mb-4">
            <h3 className="text-sm font-semibold text-ink mb-2">
              {t('dreamDetail.fragmentsTitle')}
            </h3>
            <ul className="space-y-2">
              {dream.fragments.map((frag) => (
                <li
                  key={frag.id}
                  className="bg-surface-light rounded p-3 text-ink whitespace-pre-line"
                >
                  {frag.text}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* 情绪强度（5 个圆点 + 数值） */}
        <div className="flex items-center gap-2 mb-4">
          <span className="text-xs text-ink-light">{t('dreamDetail.intensity')}</span>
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
              <span
                key={tag}
                className="rounded-full bg-primary-50 px-3 py-1 text-xs text-primary-700"
              >
                {t(`tags.preset.${tag}`, { defaultValue: tag })}
              </span>
            ))}
          </div>
        )}

        {/* 底部操作：编辑（可选）+ 关闭 */}
        <div className="flex gap-3">
          {onEdit && (
            <button
              type="button"
              onClick={() => onEdit(dream)}
              className="btn btn-primary flex-1"
            >
              {t('dreamDetail.edit')}
            </button>
          )}
          <button type="button" onClick={onClose} className="btn btn-secondary flex-1">
            {t('dreamDetail.close')}
          </button>
        </div>
      </div>
    </div>
  )
}
