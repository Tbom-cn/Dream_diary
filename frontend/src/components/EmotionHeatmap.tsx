/**
 * 情绪热力图（里程碑 8）：纯 React SVG 日历网格。
 *
 * 技术偏差说明：原计划 echarts 依赖 + wrapper；因当前环境无 Node.js 工具链
 * （与后端 Satori→resvg-py 偏差同因），改为零依赖轻量实现：
 * 日期 × 情绪日历网格（GitHub contributions 风格），色相跟随当日主导情绪、
 * 透明度跟随梦境条数，点击有记录的日期下钻当日梦境列表。
 * 仅涉及本组件，不影响系统其余图表能力。
 * 颜色通过 CSS 自定义属性读取，跟随 data-theme 自动适配主题。
 */
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import DreamDetailModal from '@/components/DreamDetailModal'
import { getEmotionHeatmap, getHeatmapDay } from '@/lib/api'
import { useThemeStore } from '@/stores/theme'
import { EMOTIONS } from '@/types'
import type { Dream, HeatmapDay } from '@/types'

/** 单元格尺寸与间距（px） */
const CELL = 14
const GAP = 3
/** 左侧星期标签栏宽 / 顶部月份标签栏高 */
const GUTTER_X = 32
const GUTTER_Y = 18

/** 从 <html> 读取 CSS 自定义属性 RGB 值，返回 hex 颜色字符串 */
function cssVarHex(name: string, fallback: string): string {
  if (typeof document === 'undefined') return fallback
  const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  if (!raw) return fallback
  const parts = raw.split(/\s+/)
  if (parts.length < 3) return fallback
  const r = parseInt(parts[0], 10)
  const g = parseInt(parts[1], 10)
  const b = parseInt(parts[2], 10)
  if (isNaN(r) || isNaN(g) || isNaN(b)) return fallback
  return `#${r.toString(16).padStart(2, '0')}${g.toString(16).padStart(2, '0')}${b.toString(16).padStart(2, '0')}`
}

/** 主导情绪 → 色相（对齐后端卡片渐变起始色，不随主题变化） */
const EMOTION_COLORS: Record<string, string> = {
  happy: '#F59E0B',
  calm: '#10B981',
  confused: '#6366F1',
  anxious: '#F97316',
  sad: '#3B82F6',
  angry: '#EF4444',
  fearful: '#8B5CF6',
  surreal: '#D946EF',
  excited: '#FBBF24',
  grateful: '#F472B6',
  loved: '#FB7185',
  proud: '#A78BFA',
  lonely: '#60A5FA',
  helpless: '#94A3B8',
  guilty: '#A16207',
  disgusted: '#84CC16',
  ashamed: '#F9A8D4',
  jealous: '#34D399',
  surprised: '#FACC15',
  numb: '#9CA3AF',
  awe: '#22D3EE',
  curious: '#2DD4BF',
  detached: '#818CF8',
  determined: '#F87171',
}

/** UTC 安全的 YYYY-MM-DD 解析（避免本地时区漂移） */
function parseDay(date: string): Date {
  return new Date(`${date}T00:00:00Z`)
}

function formatDay(date: Date): string {
  return date.toISOString().slice(0, 10)
}

/** count → 填充透明度档位（1 / 2 / 3 / 4+） */
function countOpacity(count: number): number {
  if (count <= 1) return 0.45
  if (count === 2) return 0.65
  if (count === 3) return 0.8
  return 1
}

/** 情绪显示名：命中枚举走 i18n，否则原样展示 */
function useEmotionLabel(emotion: string | null): string | null {
  const { t } = useTranslation()
  if (!emotion) return null
  return (EMOTIONS as readonly string[]).includes(emotion)
    ? t(`record.emotions.${emotion}`)
    : emotion
}

/** 生成日历网格：从 start_date 所在周的周日开始，到 end_date 为止，按周分列 */
function buildWeeks(startISO: string, endISO: string): Date[][] {
  const start = parseDay(startISO)
  const end = parseDay(endISO)
  const cursor = new Date(start)
  cursor.setUTCDate(cursor.getUTCDate() - cursor.getUTCDay()) // 回退到周日

  const weeks: Date[][] = []
  let current: Date[] = []
  while (cursor <= end) {
    current.push(new Date(cursor))
    if (current.length === 7) {
      weeks.push(current)
      current = []
    }
    cursor.setUTCDate(cursor.getUTCDate() + 1)
  }
  if (current.length > 0) weeks.push(current)
  return weeks
}

/** 单日格子 */
function DayCell({
  day,
  info,
  selected,
  x,
  y,
  onClick,
}: {
  day: Date
  info: HeatmapDay | undefined
  selected: boolean
  x: number
  y: number
  onClick: (date: string) => void
}) {
  const { t } = useTranslation()
  const emotionLabel = useEmotionLabel(info?.dominant_emotion ?? null)
  const dateStr = formatDay(day)

  const fill = info
    ? EMOTION_COLORS[info.dominant_emotion ?? ''] ?? cssVarHex('--emotion-heatmap-fallback', '#d4903e')
    : cssVarHex('--emotion-heatmap-empty', '#ede0d0')
  const opacity = info ? countOpacity(info.count) : 1

  return (
    <rect
      x={x}
      y={y}
      width={CELL}
      height={CELL}
      rx={3}
      fill={fill}
      fillOpacity={opacity}
      stroke={selected ? '#292524' : 'transparent'}
      strokeWidth={1.5}
      className={info ? 'cursor-pointer' : 'cursor-default'}
      onClick={info ? () => onClick(dateStr) : undefined}
      role={info ? 'button' : undefined}
      aria-label={
        info
          ? t('heatmap.cellAria', {
              date: dateStr,
              count: info.count,
              emotion: emotionLabel ?? '',
            })
          : undefined
      }
    >
      {info && (
        <title>
          {t('heatmap.cellTooltip', {
            date: dateStr,
            count: info.count,
            avg: info.avg_intensity,
            emotion: emotionLabel ?? '',
          })}
        </title>
      )}
    </rect>
  )
}

/** 单日下钻面板：当日梦境列表（摘要预览，点击条目查看全文） */
function DayDetail({
  date,
  onClose,
  onOpenDream,
}: {
  date: string
  onClose: () => void
  onOpenDream: (dream: Dream) => void
}) {
  const { t } = useTranslation()
  const detailQuery = useQuery({
    queryKey: ['heatmap-day', date],
    queryFn: () => getHeatmapDay(date),
  })

  return (
    <div className="mt-4 rounded-lg bg-white p-4">
      <div className="flex items-center justify-between gap-4 mb-3">
        <h4 className="font-semibold text-ink">
          {t('heatmap.dayTitle', { date })}
          {detailQuery.data && (
            <span className="ml-2 text-sm font-normal text-ink-light">
              {t('heatmap.dayTotal', { count: detailQuery.data.total })}
            </span>
          )}
        </h4>
        <button
          type="button"
          onClick={onClose}
          className="text-xl leading-none text-ink-light hover:text-ink"
          aria-label={t('heatmap.close')}
        >
          ×
        </button>
      </div>

      {detailQuery.isPending && (
        <p className="text-sm text-ink-light">{t('heatmap.loading')}</p>
      )}
      {detailQuery.isError && (
        <p className="text-sm text-error-dark">{t('heatmap.loadError')}</p>
      )}
      {detailQuery.data && detailQuery.data.dreams.length === 0 && (
        <p className="text-sm text-ink-light">{t('heatmap.dayEmpty')}</p>
      )}

      {detailQuery.data && detailQuery.data.dreams.length > 0 && (
        <ul className="space-y-3">
          {detailQuery.data.dreams.map((dream) => {
            const emotionLabel = (EMOTIONS as readonly string[]).includes(
              dream.emotion_primary,
            )
              ? t(`record.emotions.${dream.emotion_primary}`)
              : dream.emotion_primary
            return (
              <li key={dream.id} className="border-t border-surface-dark pt-3 first:border-0 first:pt-0">
                {/* 标题 + 摘要可点击：打开全文弹窗（接口已返回完整 Dream 数据，无需额外请求） */}
                <button
                  type="button"
                  onClick={() => onOpenDream(dream)}
                  className="block w-full text-left"
                >
                  <div className="flex items-center gap-2 mb-1">
                    {dream.title && (
                      <span className="text-sm font-medium text-ink">{dream.title}</span>
                    )}
                    <span className="text-xs text-ink-light">
                      {emotionLabel} · {dream.emotion_intensity}/5
                    </span>
                  </div>
                  <p className="text-sm text-ink-light line-clamp-2">{dream.summary_blurred}</p>
                </button>
                {dream.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-1.5">
                    {dream.tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded-full bg-primary-50 px-2 py-0.5 text-xs text-primary-700"
                      >
                        {t(`tags.preset.${tag}`, { defaultValue: tag })}
                      </span>
                    ))}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export default function EmotionHeatmap() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [selectedDate, setSelectedDate] = useState<string | null>(null)
  // 当前查看全文的梦境（下钻条目点击打开，null = 弹窗关闭）
  const [detailDream, setDetailDream] = useState<Dream | null>(null)

  // 订阅主题变化 → 触发重渲染，使 cssVarHex() 读取更新后的 CSS 变量
  useThemeStore((s) => s.theme)

  /** 编辑：跳转记录向导（?edit=<id>），复用三步流程预填后走 PATCH 保存 */
  const handleEdit = (dream: Dream) => {
    navigate(`/app/record?edit=${encodeURIComponent(dream.id)}`)
  }

  const heatmapQuery = useQuery({
    queryKey: ['emotion-heatmap'],
    queryFn: () => getEmotionHeatmap(3),
  })

  const data = heatmapQuery.data
  const weeks = data ? buildWeeks(data.start_date, data.end_date) : []
  const byDate = new Map((data?.days ?? []).map((d) => [d.date, d]))
  const recordedCount = data?.days.reduce((sum, d) => sum + d.count, 0) ?? 0

  /** 月份标签：某列周日所在月份与上一列不同时打标 */
  const monthLabels: { x: number; label: string }[] = []
  weeks.forEach((week, i) => {
    const month = week[0].getUTCMonth()
    if (i === 0 || month !== weeks[i - 1][0].getUTCMonth()) {
      monthLabels.push({
        x: GUTTER_X + i * (CELL + GAP),
        label: week[0].toLocaleString('en-US', { month: 'short', timeZone: 'UTC' }),
      })
    }
  })

  return (
    <section className="card p-6 mb-8">
      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <h2 className="text-lg font-semibold text-ink">{t('heatmap.title')}</h2>
          <p className="text-sm text-ink-light">{t('heatmap.subtitle')}</p>
        </div>
        {/* 图例：less → more */}
        <div className="flex items-center gap-1 text-xs text-ink-light shrink-0">
          {t('heatmap.legendLess')}
          {[0.45, 0.65, 0.8, 1].map((o) => (
            <span
              key={o}
              className="h-3 w-3 rounded-sm"
              style={{ backgroundColor: cssVarHex('--emotion-heatmap-fallback', '#d4903e'), opacity: o }}
            />
          ))}
          {t('heatmap.legendMore')}
        </div>
      </div>

      {heatmapQuery.isPending && (
        <div className="py-8 text-center text-ink-light">{t('heatmap.loading')}</div>
      )}

      {heatmapQuery.isError && (
        <div className="py-8 text-center">
          <p className="text-ink mb-3">{t('heatmap.loadError')}</p>
          <button
            type="button"
            onClick={() => void heatmapQuery.refetch()}
            className="btn btn-secondary"
          >
            {t('heatmap.retry')}
          </button>
        </div>
      )}

      {data && recordedCount === 0 && (
        <p className="py-6 text-center text-ink-light">{t('heatmap.noData')}</p>
      )}

      {data && (
        <div className="overflow-x-auto">
          <svg
            width={GUTTER_X + weeks.length * (CELL + GAP)}
            height={GUTTER_Y + 7 * (CELL + GAP)}
            role="img"
            aria-label={t('heatmap.title')}
          >
            {monthLabels.map((m) => (
              <text key={m.label + m.x} x={m.x} y={12} className="fill-stone-400" fontSize={11}>
                {m.label}
              </text>
            ))}
            {/* 星期标签：Mon / Wed / Fri（GitHub 风格隔行标注） */}
            {[
              { row: 1, label: 'Mon' },
              { row: 3, label: 'Wed' },
              { row: 5, label: 'Fri' },
            ].map(({ row, label }) => (
              <text
                key={label}
                x={0}
                y={GUTTER_Y + row * (CELL + GAP) + CELL - 2}
                className="fill-stone-400"
                fontSize={10}
              >
                {label}
              </text>
            ))}
            {weeks.map((week, col) =>
              week.map((day, row) => (
                <DayCell
                  key={formatDay(day)}
                  day={day}
                  info={byDate.get(formatDay(day))}
                  selected={selectedDate === formatDay(day)}
                  x={GUTTER_X + col * (CELL + GAP)}
                  y={GUTTER_Y + row * (CELL + GAP)}
                  onClick={setSelectedDate}
                />
              )),
            )}
          </svg>
        </div>
      )}

      {selectedDate && (
        <DayDetail
          date={selectedDate}
          onClose={() => setSelectedDate(null)}
          onOpenDream={setDetailDream}
        />
      )}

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
    </section>
  )
}
