/**
 * Tab：我的梦境（登录后的主页面）
 * 路由为 /dreams（首页 / 欢迎页占用根路由 /）
 */
import { useEffect, useState, useCallback } from 'react'
import {
  View, Text, FlatList, TouchableOpacity, StyleSheet,
  ActivityIndicator, RefreshControl, Alert,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { dreamsApi } from '@/api/dreams'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import type { Dream } from '@/types'

export default function MyDreamsScreen() {
  const { t, i18n } = useTranslation()
  const [dreams, setDreams] = useState<Dream[]>([])
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)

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

  useEffect(() => { fetchDreams() }, [])

  const handleRefresh = () => fetchDreams(1, true)
  const handleLoadMore = () => {
    if (dreams.length < total && !loading) {
      fetchDreams(page + 1)
    }
  }

  const getEmotionLabel = (emotion: string) => {
    const lang = i18n.language ?? 'zh-CN'
    return EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion
  }

  const renderDream = ({ item }: { item: Dream }) => (
    <TouchableOpacity
      style={styles.card}
      onPress={() => router.push(`/dreams/${item.id}` as any)}
    >
      <View style={styles.cardHeader}>
        <View style={[styles.emotionBadge, { backgroundColor: EMOTION_COLORS[item.emotion_primary] ?? '#6b6b8b' }]}>
          <Text style={styles.emotionText}>{getEmotionLabel(item.emotion_primary)}</Text>
        </View>
        <Text style={styles.intensity}>强度 {item.emotion_intensity}/5</Text>
      </View>
      <Text style={styles.content} numberOfLines={3}>
        {item.title || item.summary_blurred || item.content}
      </Text>
      <View style={styles.cardFooter}>
        <Text style={styles.date}>{new Date(item.occurred_at).toLocaleDateString()}</Text>
        {item.visibility === 'community' && (
          <Text style={styles.visibilityBadge}>{t('dream.community', '社区')}</Text>
        )}
      </View>
      {item.tags.length > 0 && (
        <View style={styles.tagsRow}>
          {item.tags.slice(0, 4).map((tag) => (
            <View key={tag} style={styles.tag}>
              <Text style={styles.tagText}>{tag}</Text>
            </View>
          ))}
          {item.tags.length > 4 && (
            <Text style={styles.tagMore}>+{item.tags.length - 4}</Text>
          )}
        </View>
      )}
    </TouchableOpacity>
  )

  if (loading && dreams.length === 0) {
    return (
      <View style={styles.centered}>
        <ActivityIndicator size="large" color="#8B5CF6" />
      </View>
    )
  }

  return (
    <View style={styles.container}>
      <FlatList
        data={dreams}
        keyExtractor={(item) => item.id}
        renderItem={renderDream}
        contentContainerStyle={dreams.length === 0 ? styles.emptyContainer : styles.list}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor="#8B5CF6" />
        }
        onEndReached={handleLoadMore}
        onEndReachedThreshold={0.3}
        ListEmptyComponent={
          <View style={styles.empty}>
            <Text style={styles.emptyIcon}>🌙</Text>
            <Text style={styles.emptyTitle}>{t('dream.noDreams', '还没有记录梦境')}</Text>
            <Text style={styles.emptySub}>{t('dream.recordFirst', '记录你的第一个梦境吧')}</Text>
          </View>
        }
      />
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' },
  list: { padding: 16, paddingBottom: 32 },
  emptyContainer: { flex: 1 },
  empty: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 32 },
  emptyIcon: { fontSize: 64, marginBottom: 16 },
  emptyTitle: { fontSize: 18, fontWeight: '600', color: '#e0e0ff', marginBottom: 8 },
  emptySub: { fontSize: 14, color: '#6b6b8b' },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  emotionBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  emotionText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  intensity: { fontSize: 12, color: '#6b6b8b' },
  content: { fontSize: 14, color: '#d0d0e0', lineHeight: 20, marginBottom: 10 },
  cardFooter: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  date: { fontSize: 12, color: '#6b6b8b' },
  visibilityBadge: { fontSize: 11, color: '#8B5CF6', fontWeight: '500' },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 10 },
  tag: { backgroundColor: '#2a2a4a', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6 },
  tagText: { fontSize: 11, color: '#a0a0c0' },
  tagMore: { fontSize: 11, color: '#6b6b8b', alignSelf: 'center' },
})
