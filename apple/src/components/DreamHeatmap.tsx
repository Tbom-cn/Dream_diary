/**
 * 梦境热力图（嵌入版，对齐 Web 端 EmotionHeatmap 的样式与交互）
 *
 * - 卡片标题 + 副标题 + 右上角「少 ▢▢▢▢ 多」强度图例；
 * - 顶部月份标签、左侧 Mon/Wed/Fri 星期标签（GitHub contributions 风格日历网格）；
 * - 色块颜色取当天主导情绪色，透明度随当天梦境条数递增（1 / 2 / 3 / 4+）；
 * - 点击有记录的日期下钻当日梦境列表，条目可跳转梦境详情。
 *
 * 固定展示近 3 个月（与 Web 一致），嵌入式渲染在「我的梦境」页梦境列表上方。
 */
import { useCallback, useState } from 'react'
import {
  View, Text, ScrollView, TouchableOpacity, StyleSheet, ActivityIndicator,
} from 'react-native'
import { router, useFocusEffect } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { statsApi } from '@/api/stats'
import { EMOTION_COLORS } from '@/constants/config'
import type { HeatmapResponse, HeatmapDay, HeatmapDayDetail } from '@/types'

/** 展示范围（月） */
const MONTHS = 3
/** 单元格尺寸与间距 */
const CELL = 14
const GAP = 3
/** 左侧星期标签栏宽 */
const GUTTER_X = 28
/** 图例色块颜色（与主题强调色一致） */
const LEGEND_COLOR = '#8B5CF6'

/** UTC 安全的 YYYY-MM-DD 解析（避免本地时区漂移） */
function parseDay(date: string): Date {
  return new Date(`${date}T00:00:00Z`)
}

function formatDay(date: Date): string {
  return date.toISOString().slice(0, 10)
}

/** 条数 → 填充透明度档位（1 / 2 / 3 / 4+） */
function countOpacity(count: number): number {
  if (count <= 1) return 0.45
  if (count === 2) return 0.65
  if (count === 3) return 0.8
  return 1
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

/** 星期标签：仅标注 Mon / Wed / Fri（GitHub 风格隔行标注） */
const WEEKDAY_LABELS: Record<number, string> = { 1: 'Mon', 3: 'Wed', 5: 'Fri' }

export default function DreamHeatmap() {
  const { t } = useTranslation()
  const [data, setData] = useState<HeatmapResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState<HeatmapDay | null>(null)
  const [detail, setDetail] = useState<HeatmapDayDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await statsApi.heatmap(MONTHS)
      setData(res)
    } catch {
      // 刷新失败时保留既有数据，避免界面闪空
    } finally {
      setLoading(false)
    }
  }, [])

  // 页面获得焦点时刷新：新建 / 编辑 / 删除梦境后返回自动更新
  useFocusEffect(
    useCallback(() => {
      load()
    }, [load]),
  )

  /** 点击某天：拉取当天梦境列表（无记录不响应） */
  const handleSelectDay = async (day: HeatmapDay) => {
    if (day.count === 0) return
    setSelected(day)
    setDetail(null)
    setDetailLoading(true)
    try {
      const d = await statsApi.heatmapDay(day.date)
      setDetail(d)
    } catch {
      setDetail(null)
    } finally {
      setDetailLoading(false)
    }
  }

  const weeks = data ? buildWeeks(data.start_date, data.end_date) : []
  const byDate = new Map((data?.days ?? []).map((d) => [d.date, d]))
  const recordedCount = data?.days.reduce((sum, d) => sum + d.count, 0) ?? 0

  /** 月份标签：某列周日所在月份与上一列不同时打标（英文缩写，对齐 Web） */
  const monthLabelOf = (i: number): string | null => {
    const month = weeks[i][0].getUTCMonth()
    if (i === 0 || month !== weeks[i - 1][0].getUTCMonth()) {
      return weeks[i][0].toLocaleString('en-US', { month: 'short', timeZone: 'UTC' })
    }
    return null
  }

  return (
    <View style={styles.card}>
      {/* 标题 + 副标题 + 强度图例 */}
      <View style={styles.headerRow}>
        <View style={styles.headerTextWrap}>
          <Text style={styles.title}>{t('heatmap.title', '梦境热力图')}</Text>
          <Text style={styles.subtitle}>
            {t('heatmap.subtitle', '最近 3 个月，按你的主导情绪着色；点击某天可查看详情。')}
          </Text>
        </View>
        <View style={styles.legend}>
          <Text style={styles.legendText}>{t('heatmap.legendLess', '少')}</Text>
          {[0.45, 0.65, 0.8, 1].map((o) => (
            <View key={o} style={[styles.legendBlock, { opacity: o }]} />
          ))}
          <Text style={styles.legendText}>{t('heatmap.legendMore', '多')}</Text>
        </View>
      </View>

      {loading ? (
        <View style={styles.centered}>
          <ActivityIndicator color="#8B5CF6" />
        </View>
      ) : !data || recordedCount === 0 ? (
        <Text style={styles.noData}>{t('heatmap.noData', '暂无记录数据')}</Text>
      ) : (
        <>
          <ScrollView horizontal showsHorizontalScrollIndicator={false}>
            <View>
              {/* 月份标签行（绝对定位，允许溢出） */}
              <View style={styles.monthRow}>
                {weeks.map((_, i) => {
                  const label = monthLabelOf(i)
                  if (!label) return null
                  return (
                    <Text
                      key={i}
                      style={[styles.monthText, { left: GUTTER_X + i * (CELL + GAP) }]}
                      numberOfLines={1}
                    >
                      {label}
                    </Text>
                  )
                })}
              </View>

              {/* 网格：左侧星期标签列 + 周列 */}
              <View style={styles.gridRow}>
                <View style={styles.weekdayCol}>
                  {[0, 1, 2, 3, 4, 5, 6].map((row) => (
                    <View key={row} style={styles.weekdayCell}>
                      {WEEKDAY_LABELS[row] && (
                        <Text style={styles.weekdayText}>{WEEKDAY_LABELS[row]}</Text>
                      )}
                    </View>
                  ))}
                </View>

                <View style={styles.rowGap}>
                  {weeks.map((week, wi) => (
                    <View key={wi} style={styles.colGap}>
                      {week.map((day) => {
                        const key = formatDay(day)
                        const info = byDate.get(key)
                        const active = info && info.count > 0 ? info : null
                        return (
                          <TouchableOpacity
                            key={key}
                            activeOpacity={active ? 0.6 : 1}
                            onPress={() => active && handleSelectDay(active)}
                            style={[
                              styles.cell,
                              active
                                ? {
                                    backgroundColor:
                                      EMOTION_COLORS[active.dominant_emotion ?? ''] ?? '#8B5CF6',
                                    opacity: countOpacity(active.count),
                                  }
                                : styles.cellEmpty,
                              selected?.date === key && styles.cellSelected,
                            ]}
                          />
                        )
                      })}
                    </View>
                  ))}
                </View>
              </View>
            </View>
          </ScrollView>

          {/* 当日详情：点击某天后展示当天梦境列表 */}
          {selected && (
            <View style={styles.detail}>
              <Text style={styles.detailTitle}>
                {selected.date} · {t('heatmap.count', '{{count}} 个梦境', { count: selected.count })}
              </Text>
              {detailLoading ? (
                <ActivityIndicator color="#8B5CF6" style={{ marginTop: 8 }} />
              ) : detail && detail.dreams.length > 0 ? (
                detail.dreams.map((dream) => (
                  <TouchableOpacity
                    key={dream.id}
                    style={styles.dreamRow}
                    onPress={() => router.push(`/dreams/${dream.id}` as any)}
                  >
                    <View
                      style={[
                        styles.dreamDot,
                        { backgroundColor: EMOTION_COLORS[dream.emotion_primary] ?? '#6b6b8b' },
                      ]}
                    />
                    <View style={styles.dreamTextWrap}>
                      <Text style={styles.dreamTitle} numberOfLines={1}>
                        {dream.title || t('heatmap.untitled', '未命名梦境')}
                      </Text>
                      <Text style={styles.dreamSummary} numberOfLines={2}>
                        {dream.summary_blurred || dream.content}
                      </Text>
                    </View>
                  </TouchableOpacity>
                ))
              ) : (
                <Text style={styles.detailEmpty}>{t('heatmap.dayEmpty', '这一天没有梦境记录。')}</Text>
              )}
            </View>
          )}
        </>
      )}
    </View>
  )
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 16,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  headerRow: {
    flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between',
    gap: 8, marginBottom: 16,
  },
  headerTextWrap: { flex: 1 },
  title: { fontSize: 16, fontWeight: '600', color: '#e0e0ff' },
  subtitle: { fontSize: 12, color: '#a0a0c0', marginTop: 4, lineHeight: 17 },
  legend: { flexDirection: 'row', alignItems: 'center', gap: 3, marginTop: 3 },
  legendText: { fontSize: 11, color: '#6b6b8b' },
  legendBlock: { width: 12, height: 12, borderRadius: 2, backgroundColor: LEGEND_COLOR },
  centered: { paddingVertical: 24, alignItems: 'center' },
  noData: { fontSize: 13, color: '#6b6b8b', textAlign: 'center', paddingVertical: 24 },
  monthRow: { height: 14 },
  monthText: { position: 'absolute', top: 0, fontSize: 10, color: '#6b6b8b' },
  gridRow: { flexDirection: 'row' },
  weekdayCol: { width: GUTTER_X, gap: GAP },
  weekdayCell: { height: CELL, justifyContent: 'center' },
  weekdayText: { fontSize: 9, color: '#6b6b8b' },
  rowGap: { flexDirection: 'row', gap: GAP },
  colGap: { gap: GAP },
  cell: { width: CELL, height: CELL, borderRadius: 3 },
  cellEmpty: { backgroundColor: '#1a1a2e' },
  cellSelected: { borderWidth: 1.5, borderColor: '#fff' },
  detail: { marginTop: 16, borderTopWidth: 0.5, borderTopColor: '#2a2a4a', paddingTop: 12 },
  detailTitle: { fontSize: 13, fontWeight: '600', color: '#c4b5fd', marginBottom: 8 },
  detailEmpty: { fontSize: 12, color: '#6b6b8b' },
  dreamRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 8 },
  dreamDot: { width: 8, height: 8, borderRadius: 4 },
  dreamTextWrap: { flex: 1 },
  dreamTitle: { fontSize: 13, color: '#e0e0ff', fontWeight: '600', marginBottom: 2 },
  dreamSummary: { fontSize: 12, color: '#a0a0c0', lineHeight: 17 },
})
