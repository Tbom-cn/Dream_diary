/**
 * 社区页面
 */
import { useEffect, useState, useCallback } from 'react'
import {
  View, Text, FlatList, TouchableOpacity, StyleSheet,
  ActivityIndicator, RefreshControl,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { communityApi } from '@/api/community'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import type { CommunityCard, CommunityFeedTab } from '@/types'

const TABS: CommunityFeedTab[] = ['latest', 'most_liked', 'favorites']

/** feed tab → i18n key 后缀（i18n 资源中使用 camelCase，如 mostLiked） */
const TAB_I18N_KEY: Record<CommunityFeedTab, string> = {
  latest: 'latest',
  most_liked: 'mostLiked',
  favorites: 'favorites',
}

export default function CommunityScreen() {
  const { t, i18n } = useTranslation()
  const [cards, setCards] = useState<CommunityCard[]>([])
  const [tab, setTab] = useState<CommunityFeedTab>('latest')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)

  const fetchFeed = useCallback(async (tabVal: CommunityFeedTab, pageNum = 1, isRefresh = false) => {
    try {
      if (isRefresh) setRefreshing(true)
      else if (pageNum === 1) setLoading(true)
      const res = await communityApi.feed(tabVal, pageNum)
      if (pageNum === 1) setCards(res.items)
      else setCards((prev) => [...prev, ...res.items])
      setTotal(res.total)
      setPage(pageNum)
    } catch {
      // 静默处理
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => { fetchFeed(tab) }, [tab])

  const handleTabChange = (newTab: CommunityFeedTab) => {
    setTab(newTab)
    setCards([])
    setPage(1)
    setLoading(true)
  }

  const handleLike = async (dreamId: string, index: number) => {
    try {
      const result = await communityApi.toggleLike(dreamId)
      const updated = [...cards]
      updated[index] = { ...updated[index], liked_by_me: result.liked, like_count: result.count }
      setCards(updated)
    } catch {}
  }

  const handleFavorite = async (dreamId: string, index: number) => {
    try {
      const result = await communityApi.toggleFavorite(dreamId)
      const updated = [...cards]
      updated[index] = { ...updated[index], favorited_by_me: result.liked, favorite_count: result.count }
      setCards(updated)
    } catch {}
  }

  const getEmotionLabel = (emotion: string) => {
    const lang = i18n.language ?? 'zh-CN'
    return EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion
  }

  /** 关键词/标签本地化：预置标签命中 i18n 则翻译，自定义词回退原文 */
  const getTagLabel = (tag: string) => t(`tags.preset.${tag}`, { defaultValue: tag })

  const renderCard = ({ item, index }: { item: CommunityCard; index: number }) => (
    <TouchableOpacity
      style={styles.card}
      onPress={() => router.push(`/community/${item.id}` as any)}
    >
      <View style={styles.cardHeader}>
        <View style={[styles.emotionBadge, { backgroundColor: EMOTION_COLORS[item.emotion_primary] ?? '#6b6b8b' }]}>
          <Text style={styles.emotionText}>{getEmotionLabel(item.emotion_primary)}</Text>
        </View>
        <Text style={styles.author}>@{item.author_alias}</Text>
      </View>

      <Text style={styles.content} numberOfLines={4}>{item.summary_blurred}</Text>

      {item.tags.length > 0 && (
        <View style={styles.tagsRow}>
          {item.tags.slice(0, 3).map((tag) => (
            <View key={tag} style={styles.tag}>
              <Text style={styles.tagText}>{getTagLabel(tag)}</Text>
            </View>
          ))}
        </View>
      )}

      <View style={styles.cardFooter}>
        <TouchableOpacity style={styles.actionBtn} onPress={() => handleLike(item.id, index)}>
          <Text style={[styles.actionIcon, item.liked_by_me && { color: '#EC4899' }]}>
            {item.liked_by_me ? '💜' : '🤍'}
          </Text>
          <Text style={styles.actionCount}>{item.like_count}</Text>
        </TouchableOpacity>

        <TouchableOpacity style={styles.actionBtn} onPress={() => handleFavorite(item.id, index)}>
          <Text style={[styles.actionIcon, item.favorited_by_me && { color: '#F59E0B' }]}>
            {item.favorited_by_me ? '⭐' : '☆'}
          </Text>
          <Text style={styles.actionCount}>{item.favorite_count}</Text>
        </TouchableOpacity>

        <View style={styles.actionBtn}>
          <Text style={styles.actionIcon}>💬</Text>
          <Text style={styles.actionCount}>{item.comment_count}</Text>
        </View>

        {item.resonance_count > 0 && (
          <Text style={styles.resonance}>{t('community.resonance', '{{count}}人', { count: item.resonance_count })}</Text>
        )}
      </View>
    </TouchableOpacity>
  )

  return (
    <View style={styles.container}>
      {/* Tab 切换 */}
      <View style={styles.tabBar}>
        {TABS.map((tKey) => (
          <TouchableOpacity
            key={tKey}
            style={[styles.tabItem, tab === tKey && styles.tabActive]}
            onPress={() => handleTabChange(tKey)}
          >
            <Text style={[styles.tabText, tab === tKey && styles.tabTextActive]}>
              {t(`community.tabs.${TAB_I18N_KEY[tKey]}`, tKey)}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {loading && cards.length === 0 ? (
        <View style={styles.centered}>
          <ActivityIndicator size="large" color="#8B5CF6" />
        </View>
      ) : (
        <FlatList
          data={cards}
          keyExtractor={(item) => item.id}
          renderItem={renderCard}
          contentContainerStyle={cards.length === 0 ? styles.emptyContainer : styles.list}
          refreshControl={
            <RefreshControl refreshing={refreshing} onRefresh={() => fetchFeed(tab, 1, true)} tintColor="#8B5CF6" />
          }
          onEndReached={() => {
            if (cards.length < total && !loading) fetchFeed(tab, page + 1)
          }}
          onEndReachedThreshold={0.3}
          ListEmptyComponent={
            <View style={styles.empty}>
              <Text style={styles.emptyIcon}>🌐</Text>
              <Text style={styles.emptyText}>{t('community.noCards', '暂无社区内容')}</Text>
            </View>
          }
        />
      )}
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' },
  tabBar: { flexDirection: 'row', paddingHorizontal: 16, paddingVertical: 10, gap: 8 },
  tabItem: {
    flex: 1, paddingVertical: 8, borderRadius: 8, alignItems: 'center',
    backgroundColor: '#16213e', borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  tabActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  tabText: { fontSize: 13, color: '#a0a0c0', fontWeight: '500' },
  tabTextActive: { color: '#fff' },
  list: { padding: 16, paddingBottom: 32 },
  emptyContainer: { flex: 1 },
  empty: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 32 },
  emptyIcon: { fontSize: 48, marginBottom: 16 },
  emptyText: { fontSize: 14, color: '#6b6b8b' },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  emotionBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  emotionText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  author: { fontSize: 12, color: '#6b6b8b' },
  content: { fontSize: 14, color: '#d0d0e0', lineHeight: 20, marginBottom: 10 },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 10 },
  tag: { backgroundColor: '#2a2a4a', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6 },
  tagText: { fontSize: 11, color: '#a0a0c0' },
  cardFooter: { flexDirection: 'row', alignItems: 'center', gap: 16 },
  actionBtn: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  actionIcon: { fontSize: 16 },
  actionCount: { fontSize: 13, color: '#a0a0c0' },
  resonance: { fontSize: 11, color: '#8B5CF6', marginLeft: 'auto' },
})