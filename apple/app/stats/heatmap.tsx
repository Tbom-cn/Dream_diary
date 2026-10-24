/**
 * 梦境热力图页
 *
 * 以日历网格展示近 N 个月每天记录梦境的数量与主导情绪：
 * - 色块颜色取当天主导情绪色，透明度随记录数量 / 平均强度递增；
 * - 点击某天查看当天梦境列表。
 */
import { useCallback, useEffect, useState } from 'react'
import {
  View, Text, ScrollView, TouchableOpacity, StyleSheet,
  ActivityIndicator,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { statsApi } from '@/api/stats'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import type { HeatmapResponse, HeatmapDay, HeatmapDayDetail } from '@/types'

/** 可选时间范围（月） */
const RANGE_OPTIONS = [1, 3, 6, 12] as const

const WEEKDAY_KEYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']

export default function HeatmapScreen() {
  const { t, i18n } = useTranslation()
  const [months, setMonths] = useState<number>(3)
  const [data, setData] = useState<HeatmapResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState<HeatmapDay | null>(null)
  const [detail, setDetail] = useState<HeatmapDayDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const lang = i18n.language ?? 'zh-CN'

  const load = useCallback(async (m: number) => {
    setLoading(true)
    try {
      const res = await statsApi.heatmap(m)
      setData(res)
      setSelected(null)
      setDetail(null)
    } catch {
      setData(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load(months) }, [months, load])

  const handleSelectDay = async (day: HeatmapDay) => {
    if (day.count === 0) return
    setSelected(day)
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

  const getEmotionLabel = (emotion: string | null) => {
    if (!emotion) return ''
    return EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion
  }

  // 按周分列：首列按起始日星期补齐空位
  const buildWeeks = (days: HeatmapDay[]): (HeatmapDay | null)[][] => {
    if (days.length === 0) return []
    const first = new Date(`${days[0].date}T00:00:00`)
    const lead = first.getDay()
    const cells: (HeatmapDay | null)[] = [...Array(lead).fill(null), ...days]
    while (cells.length % 7 !== 0) cells.push(null)
    const weeks: (HeatmapDay | null)[][] = []
    for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))
    return weeks
  }

  /** 色块透明度随强度递增（数量越多越实） */
  const cellOpacity = (day: HeatmapDay) => 0.35 + Math.min(day.avg_intensity, 5) / 5 * 0.65

  const weeks = data ? buildWeeks(data.days) : []

  return (
    <View style={styles.container}>
      {/* 顶部导航 */}
      <View style={styles.header}>
        <TouchableOpacity style={styles.backBtn} onPress={() => router.back()}>
          <Text style={styles.backText}>‹ {t('common.back', '返回')}</Text>
        </TouchableOpacity>
        <Text style={styles.headerTitle}>{t('heatmap.title', '梦境热力图')}</Text>
        <View style={styles.backBtn} />
      </View>

      <ScrollView contentContainerStyle={styles.scroll}>
        {/* 时间范围切换 */}
        <View style={styles.rangeRow}>
          {RANGE_OPTIONS.map((m) => (
            <TouchableOpacity
              key={m}
              style={[styles.rangeBtn, months === m && styles.rangeActive]}
              onPress={() => setMonths(m)}
            >
              <Text style={[styles.rangeText, months === m && styles.rangeTextActive]}>
                {t('heatmap.months', '{{count}} 个月', { count: m })}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        {loading ? (
          <View style={styles.centered}>
            <ActivityIndicator size="large" color="#8B5CF6" />
          </View>
        ) : !data || data.days.length === 0 ? (
          <View style={styles.centered}>
            <Text style={styles.emptyIcon}>🗓️</Text>
            <Text style={styles.emptyText}>{t('heatmap.noData', '暂无记录数据')}</Text>
          </View>
        ) : (
          <>
            {/* 热力网格 */}
            <View style={styles.card}>
              <View style={styles.weekdayCol}>
                {WEEKDAY_KEYS.map((k) => (
                  <Text key={k} style={styles.weekdayText}>
                    {t(`heatmap.weekdays.${k}`, k)}
                  </Text>
                ))}
              </View>
              <ScrollView horizontal showsHorizontalScrollIndicator={false}>
                <View style={styles.grid}>
                  {weeks.map((week, wi) => (
                    <View key={wi} style={styles.gridCol}>
                      {week.map((day, di) => (
                        <TouchableOpacity
                          key={di}
                          activeOpacity={day && day.count > 0 ? 0.6 : 1}
                          onPress={() => day && handleSelectDay(day)}
                          style={[
                            styles.cell,
                            day && day.count > 0
                              ? {
                                  backgroundColor: EMOTION_COLORS[day.dominant_emotion ?? ''] ?? '#8B5CF6',
                                  opacity: cellOpacity(day),
                                }
                              : styles.cellEmpty,
                            selected?.date === day?.date && styles.cellSelected,
                          ]}
                        />
                      ))}
                    </View>
                  ))}
                </View>
              </ScrollView>
            </View>

            <Text style={styles.hint}>
              {t('heatmap.rangeHint', '{{start}} 至 {{end}}', { start: data.start_date, end: data.end_date })}
            </Text>

            {/* 当日详情 */}
            {selected && (
              <View style={styles.card}>
                <Text style={styles.detailTitle}>
                  {selected.date} · {t('heatmap.count', '{{count}} 个梦境', { count: selected.count })}
                  {selected.dominant_emotion ? ` · ${getEmotionLabel(selected.dominant_emotion)}` : ''}
                </Text>
                {detailLoading ? (
                  <ActivityIndicator color="#8B5CF6" style={{ marginTop: 12 }} />
                ) : (
                  detail?.dreams.map((dream) => (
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
                )}
              </View>
            )}
          </>
        )}
      </ScrollView>
    </View>
  )
}

const CELL = 16

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 12, paddingTop: 56, paddingBottom: 12,
    borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a',
  },
  backBtn: { minWidth: 72 },
  backText: { color: '#8B5CF6', fontSize: 16 },
  headerTitle: { color: '#e0e0ff', fontSize: 17, fontWeight: '600' },
  scroll: { padding: 16, paddingBottom: 40 },
  centered: { paddingVertical: 48, alignItems: 'center', gap: 12 },
  emptyIcon: { fontSize: 40 },
  emptyText: { color: '#6b6b8b', fontSize: 14 },
  rangeRow: { flexDirection: 'row', gap: 8, marginBottom: 16 },
  rangeBtn: {
    flex: 1, paddingVertical: 8, borderRadius: 8, alignItems: 'center',
    backgroundColor: '#16213e', borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  rangeActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  rangeText: { fontSize: 12, color: '#a0a0c0' },
  rangeTextActive: { color: '#fff', fontWeight: '600' },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  weekdayCol: { position: 'absolute', left: 16, top: 16, gap: 2 },
  weekdayText: { fontSize: 9, color: '#6b6b8b', height: CELL, lineHeight: CELL },
  grid: { flexDirection: 'row', gap: 3, marginLeft: 22 },
  gridCol: { gap: 3 },
  cell: { width: CELL, height: CELL, borderRadius: 4 },
  cellEmpty: { backgroundColor: '#1a1a2e' },
  cellSelected: { borderWidth: 1.5, borderColor: '#fff' },
  hint: { fontSize: 11, color: '#6b6b8b', textAlign: 'center', marginBottom: 16 },
  detailTitle: { fontSize: 14, fontWeight: '600', color: '#c4b5fd', marginBottom: 12 },
  dreamRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10 },
  dreamDot: { width: 8, height: 8, borderRadius: 4 },
  dreamTextWrap: { flex: 1 },
  dreamTitle: { fontSize: 14, color: '#e0e0ff', fontWeight: '600', marginBottom: 2 },
  dreamSummary: { fontSize: 12, color: '#a0a0c0', lineHeight: 17 },
})
