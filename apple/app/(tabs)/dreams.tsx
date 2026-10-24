/**
 * Tab：我的梦境（登录后的主页面）
 * 路由为 /dreams（首页 / 欢迎页占用根路由 /）
 *
 * 页面结构对齐 Web 端 Dashboard：
 * - 顶部欢迎信息（display_name / email）+「记录新梦境」按钮（跳转记录页）；
 * - 梦境热力图（近 3 个月，按主导情绪着色，点击某天下钻当日梦境）；
 * - 你的梦境列表（含数量）。
 *
 * 每条梦境卡片支持 解读 / 分享 / 编辑 / 删除：
 * - 解读：跳转详情页并自动发起解读（对齐 Web 首次进入解读页的行为）；
 * - 分享：打开 ShareModal（公开链接 + 卡片预览 + 多渠道分享），高风险梦境不展示；
 * - 编辑：跳转编辑页复用记录表单，预填原内容后 PATCH 更新；
 * - 删除：二次确认后删除并刷新列表。
 */
import { useState, useCallback } from 'react'
import {
  View, Text, FlatList, TouchableOpacity, StyleSheet,
  ActivityIndicator, RefreshControl, Alert,
} from 'react-native'
import { router, useFocusEffect } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { dreamsApi } from '@/api/dreams'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import { useAuthStore } from '@/stores/auth'
import DreamHeatmap from '@/components/DreamHeatmap'
import ShareModal from '@/components/ShareModal'
import type { Dream } from '@/types'

export default function MyDreamsScreen() {
  const { t, i18n } = useTranslation()
  const user = useAuthStore((s) => s.user)
  const [dreams, setDreams] = useState<Dream[]>([])
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  /** 待分享的梦境（非空时打开 ShareModal） */
  const [shareDream, setShareDream] = useState<Dream | null>(null)

  const fetchDreams = useCallback(async (pageNum = 1, isRefresh = false) => {
    try {
      if (isRefresh) setRefreshing(true)
      else if (pageNum === 1) setLoading(true)

      const res = await dreamsApi.list(pageNum, 20)
      if (pageNum === 1) {
        setDreams(res.items)
      } else {
        setDreams((prev) => [...prev, ...res.items])
      }
      setTotal(res.total)
      setPage(pageNum)
    } catch (e: any) {
      if (e?.status !== 401) {
        Alert.alert(t('common.error', '错误'), t('common.networkError', '网络错误'))
      }
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [t])

  // 页面获得焦点时刷新：编辑 / 新建 / 删除后返回自动更新
  useFocusEffect(
    useCallback(() => {
      fetchDreams()
    }, [fetchDreams]),
  )

  const handleRefresh = () => fetchDreams(1, true)
  const handleLoadMore = () => {
    if (dreams.length < total && !loading) {
      fetchDreams(page + 1)
    }
  }

  /** 删除梦境：二次确认后删除并刷新列表 */
  const handleDelete = (id: string) => {
    Alert.alert(t('dream.delete', '删除'), t('dream.deleteConfirm', '确定删除这个梦境？'), [
      { text: t('common.cancel', '取消'), style: 'cancel' },
      {
        text: t('common.delete', '删除'), style: 'destructive',
        onPress: async () => {
          try {
            await dreamsApi.delete(id)
            fetchDreams(1)
          } catch (e: any) {
            Alert.alert(t('common.error', '错误'), e?.message ?? t('common.networkError', '网络错误'))
          }
        },
      },
    ])
  }

  const getEmotionLabel = (emotion: string) => {
    const lang = i18n.language ?? 'zh-CN'
    return EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion
  }

  const renderDream = ({ item }: { item: Dream }) => (
    <View style={styles.card}>
      <TouchableOpacity
        style={styles.cardBody}
        onPress={() => router.push(`/dreams/${item.id}` as any)}
      >
        <View style={styles.cardHeader}>
          <View style={[styles.emotionBadge, { backgroundColor: EMOTION_COLORS[item.emotion_primary] ?? '#6b6b8b' }]}>
            <Text style={styles.emotionText}>{getEmotionLabel(item.emotion_primary)}</Text>
          </View>
          <Text style={styles.intensity}>{t('dream.emotionIntensity', '强度')} {item.emotion_intensity}/5</Text>
        </View>
        <Text style={styles.content} numberOfLines={3}>
          {item.title || item.summary_blurred || item.content}
        </Text>
        <View style={styles.cardFooter}>
          <Text style={styles.date}>{new Date(item.occurred_at).toLocaleDateString()}</Text>
        </View>
        {item.tags.length > 0 && (
          <View style={styles.tagsRow}>
            {item.tags.slice(0, 4).map((tag) => (
              <View key={tag} style={styles.tag}>
                <Text style={styles.tagText}>{t(`tags.preset.${tag}`, { defaultValue: tag })}</Text>
              </View>
            ))}
            {item.tags.length > 4 && (
              <Text style={styles.tagMore}>+{item.tags.length - 4}</Text>
            )}
          </View>
        )}
      </TouchableOpacity>

      {/* 卡片操作（右下角）：解读 / 分享 / 编辑 / 删除 */}
      <View style={styles.actionsRow}>
        <TouchableOpacity
          style={styles.actionBtn}
          hitSlop={8}
          onPress={() => router.push(`/dreams/${item.id}?interpret=1` as any)}
        >
          <Text style={styles.actionText}>{t('dream.analyze', '解读')}</Text>
        </TouchableOpacity>
        {!item.is_high_risk && (
          <TouchableOpacity style={styles.actionBtn} hitSlop={8} onPress={() => setShareDream(item)}>
            <Text style={styles.actionText}>{t('common.share', '分享')}</Text>
          </TouchableOpacity>
        )}
        <TouchableOpacity
          style={styles.actionBtn}
          hitSlop={8}
          onPress={() => router.push(`/dreams/edit/${item.id}` as any)}
        >
          <Text style={styles.actionText}>{t('dream.edit', '编辑')}</Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.actionBtn} hitSlop={8} onPress={() => handleDelete(item.id)}>
          <Text style={[styles.actionText, styles.actionDanger]}>{t('common.delete', '删除')}</Text>
        </TouchableOpacity>
      </View>
    </View>
  )

  /** 列表头部：欢迎信息 + 记录入口 + 梦境热力图 + 列表标题（对齐 Web 端 Dashboard） */
  const ListHeader = (
    <View>
      <View style={styles.welcomeRow}>
        <View style={styles.welcomeTextWrap}>
          <Text style={styles.welcome}>
            {t('dashboard.welcome', '欢迎，{{name}}', { name: user?.display_name || user?.email || '' })}
          </Text>
          <Text style={styles.welcomeSub}>{t('dashboard.subtitle', '这是你的专属梦境空间。')}</Text>
        </View>
        <TouchableOpacity style={styles.recordBtn} onPress={() => router.push('/record')}>
          <Text style={styles.recordBtnText}>{t('dashboard.newDream', '记录新梦境')}</Text>
        </TouchableOpacity>
      </View>

      <DreamHeatmap />

      <View style={styles.listHeaderRow}>
        <Text style={styles.listTitle}>{t('dashboard.dreamsTitle', '你的梦境')}</Text>
        <Text style={styles.listCount}>
          {t('dashboard.dreamCount', '{{count}} 个梦境', { count: total })}
        </Text>
      </View>
    </View>
  )

  return (
    <View style={styles.container}>
      <FlatList
        data={dreams}
        keyExtractor={(item) => item.id}
        renderItem={renderDream}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor="#8B5CF6" />
        }
        onEndReached={handleLoadMore}
        onEndReachedThreshold={0.3}
        ListHeaderComponent={ListHeader}
        ListEmptyComponent={
          loading ? (
            <View style={styles.emptyLoading}>
              <ActivityIndicator color="#8B5CF6" />
            </View>
          ) : (
            <View style={styles.empty}>
              <Text style={styles.emptyIcon}>🌙</Text>
              <Text style={styles.emptyTitle}>{t('dream.noDreams', '还没有记录梦境')}</Text>
              <Text style={styles.emptySub}>{t('dream.recordFirst', '记录你的第一个梦境吧')}</Text>
            </View>
          )
        }
      />

      <ShareModal
        dream={shareDream}
        visible={shareDream !== null}
        onClose={() => setShareDream(null)}
      />
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  list: { padding: 16, paddingBottom: 32 },
  // 欢迎信息 + 记录入口（对齐 Web 端 Dashboard 顶部）
  welcomeRow: {
    flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between',
    gap: 12, marginBottom: 16,
  },
  welcomeTextWrap: { flex: 1 },
  welcome: { fontSize: 20, fontWeight: '700', color: '#e0e0ff' },
  welcomeSub: { fontSize: 13, color: '#a0a0c0', marginTop: 4, lineHeight: 18 },
  recordBtn: { backgroundColor: '#8B5CF6', paddingHorizontal: 14, paddingVertical: 9, borderRadius: 10 },
  recordBtnText: { color: '#fff', fontSize: 13, fontWeight: '600' },
  // 列表标题行（你的梦境 + 数量）
  listHeaderRow: {
    flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between',
    marginBottom: 12, marginTop: 4,
  },
  listTitle: { fontSize: 16, fontWeight: '600', color: '#e0e0ff' },
  listCount: { fontSize: 12, color: '#6b6b8b' },
  // 列表加载 / 空态（随列表内容滚动）
  emptyLoading: { paddingVertical: 48, alignItems: 'center' },
  empty: { justifyContent: 'center', alignItems: 'center', paddingVertical: 32 },
  emptyIcon: { fontSize: 64, marginBottom: 16 },
  emptyTitle: { fontSize: 18, fontWeight: '600', color: '#e0e0ff', marginBottom: 8 },
  emptySub: { fontSize: 14, color: '#6b6b8b' },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a', overflow: 'hidden',
  },
  cardBody: { padding: 16, paddingBottom: 10 },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  emotionBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  emotionText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  intensity: { fontSize: 12, color: '#6b6b8b' },
  content: { fontSize: 14, color: '#d0d0e0', lineHeight: 20, marginBottom: 10 },
  cardFooter: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  date: { fontSize: 12, color: '#6b6b8b' },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 10 },
  tag: { backgroundColor: '#2a2a4a', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6 },
  tagText: { fontSize: 11, color: '#a0a0c0' },
  tagMore: { fontSize: 11, color: '#6b6b8b', alignSelf: 'center' },
  actionsRow: {
    flexDirection: 'row', justifyContent: 'flex-end', alignItems: 'center',
    gap: 22, paddingHorizontal: 16, paddingVertical: 12,
    borderTopWidth: 0.5, borderTopColor: '#2a2a4a',
  },
  actionBtn: { paddingVertical: 2 },
  actionText: { fontSize: 13, color: '#a0a0c0' },
  actionDanger: { color: '#EF4444' },
})
