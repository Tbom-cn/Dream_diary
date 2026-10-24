/**
 * 社区卡片详情页
 *
 * 展示单条社区梦境卡片的完整（模糊化）内容、互动状态与评论，并支持：
 * - 点赞 / 收藏（就地更新计数）；
 * - 发表评论（发布后重新拉取评论列表）；
 * - 举报卡片或评论。
 */
import { useCallback, useEffect, useState } from 'react'
import {
  View, Text, ScrollView, TouchableOpacity, StyleSheet,
  ActivityIndicator, TextInput, Alert, KeyboardAvoidingView, Platform,
} from 'react-native'
import { router, useLocalSearchParams } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { communityApi } from '@/api/community'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import { REPORT_REASON_CODES } from '@/types'
import type { CommunityCardDetail, CommunityComment, ReportReasonCode } from '@/types'

export default function CommunityCardDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { t, i18n } = useTranslation()
  const [card, setCard] = useState<CommunityCardDetail | null>(null)
  const [comments, setComments] = useState<CommunityComment[]>([])
  const [loading, setLoading] = useState(true)
  const [commentInput, setCommentInput] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const lang = i18n.language ?? 'zh-CN'

  const load = useCallback(async () => {
    if (!id) return
    try {
      setLoading(true)
      const detail = await communityApi.cardDetail(id)
      setCard(detail)
      setComments(detail.comments ?? [])
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? t('community.loadFailed', '加载失败'))
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => { load() }, [load])

  const getEmotionLabel = (emotion: string) =>
    EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion

  const handleLike = async () => {
    if (!card) return
    try {
      const result = await communityApi.toggleLike(card.id)
      setCard({ ...card, liked_by_me: result.liked, like_count: result.count })
    } catch {}
  }

  const handleFavorite = async () => {
    if (!card) return
    try {
      const result = await communityApi.toggleFavorite(card.id)
      setCard({ ...card, favorited_by_me: result.liked, favorite_count: result.count })
    } catch {}
  }

  const handleSubmitComment = async () => {
    if (!card) return
    const content = commentInput.trim()
    if (!content) return
    setSubmitting(true)
    try {
      await communityApi.createComment(card.id, content)
      setCommentInput('')
      const latest = await communityApi.comments(card.id)
      setComments(latest)
      setCard({ ...card, comment_count: latest.length })
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? t('community.commentFailed', '评论失败'))
    } finally {
      setSubmitting(false)
    }
  }

  const submitReport = async (reason: ReportReasonCode, commentId?: string) => {
    if (!card) return
    try {
      await communityApi.report({
        target_type: commentId ? 'comment' : 'dream',
        dream_id: commentId ? null : card.id,
        comment_id: commentId ?? null,
        reason_code: reason,
      })
      Alert.alert('', t('community.reportSubmitted', '举报已提交，我们会尽快处理'))
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? t('community.reportFailed', '举报失败'))
    }
  }

  /** 举报原因选择（以 Alert 形式列出可选原因） */
  const openReportSheet = (commentId?: string) => {
    Alert.alert(
      t('community.report', '举报'),
      t('community.reportReason', '请选择举报原因'),
      [
        ...REPORT_REASON_CODES.map((code) => ({
          text: t(`community.reportReasons.${code}`, code),
          onPress: () => { submitReport(code, commentId) },
        })),
        { text: t('common.cancel', '取消'), style: 'cancel' as const },
      ],
    )
  }

  if (loading) {
    return (
      <View style={styles.centered}>
        <ActivityIndicator size="large" color="#8B5CF6" />
      </View>
    )
  }

  if (!card) {
    return (
      <View style={styles.centered}>
        <Text style={styles.errorText}>{t('community.cardNotFound', '内容不存在或已下架')}</Text>
        <TouchableOpacity style={styles.retryBtn} onPress={load}>
          <Text style={styles.retryText}>{t('common.retry', '重试')}</Text>
        </TouchableOpacity>
      </View>
    )
  }

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <View style={styles.header}>
        <TouchableOpacity style={styles.headerBtn} onPress={() => router.back()}>
          <Text style={styles.backText}>‹ {t('common.back', '返回')}</Text>
        </TouchableOpacity>
        <Text style={styles.headerTitle}>{t('community.cardDetail', '梦境卡片')}</Text>
        <TouchableOpacity style={styles.headerBtn} onPress={() => openReportSheet()}>
          <Text style={styles.reportText}>{t('community.report', '举报')}</Text>
        </TouchableOpacity>
      </View>

      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
        {/* 卡片主体 */}
        <View style={styles.card}>
          <View style={styles.cardHeader}>
            <View
              style={[
                styles.emotionBadge,
                { backgroundColor: EMOTION_COLORS[card.emotion_primary] ?? '#6b6b8b' },
              ]}
            >
              <Text style={styles.emotionText}>{getEmotionLabel(card.emotion_primary)}</Text>
            </View>
            <Text style={styles.author}>@{card.author_alias}</Text>
          </View>

          <Text style={styles.content}>{card.content_blurred}</Text>

          {card.tags.length > 0 && (
            <View style={styles.tagsRow}>
              {card.tags.map((tag) => (
                <View key={tag} style={styles.tag}>
                  <Text style={styles.tagText}>{t(`tags.preset.${tag}`, { defaultValue: tag })}</Text>
                </View>
              ))}
            </View>
          )}

          <Text style={styles.date}>{new Date(card.created_at).toLocaleString()}</Text>

          <View style={styles.cardFooter}>
            <TouchableOpacity style={styles.actionBtn} onPress={handleLike}>
              <Text style={[styles.actionIcon, card.liked_by_me && { color: '#EC4899' }]}>
                {card.liked_by_me ? '💜' : '🤍'}
              </Text>
              <Text style={styles.actionCount}>{card.like_count}</Text>
            </TouchableOpacity>

            <TouchableOpacity style={styles.actionBtn} onPress={handleFavorite}>
              <Text style={[styles.actionIcon, card.favorited_by_me && { color: '#F59E0B' }]}>
                {card.favorited_by_me ? '⭐' : '☆'}
              </Text>
              <Text style={styles.actionCount}>{card.favorite_count}</Text>
            </TouchableOpacity>

            <View style={styles.actionBtn}>
              <Text style={styles.actionIcon}>💬</Text>
              <Text style={styles.actionCount}>{card.comment_count}</Text>
            </View>
          </View>
        </View>

        {/* 评论列表 */}
        <Text style={styles.sectionTitle}>
          {t('community.comments', '评论')} ({comments.length})
        </Text>
        {comments.length === 0 ? (
          <Text style={styles.emptyText}>{t('community.noComments', '还没有评论，来说点什么吧')}</Text>
        ) : (
          comments.map((comment) => (
            <View key={comment.id} style={styles.comment}>
              <View style={styles.commentHeader}>
                <Text style={styles.commentAuthor}>@{comment.author_alias}</Text>
                <TouchableOpacity onPress={() => openReportSheet(comment.id)}>
                  <Text style={styles.commentReport}>{t('community.report', '举报')}</Text>
                </TouchableOpacity>
              </View>
              <Text style={styles.commentContent}>{comment.content}</Text>
              <Text style={styles.commentDate}>{new Date(comment.created_at).toLocaleString()}</Text>
            </View>
          ))
        )}
      </ScrollView>

      {/* 评论输入 */}
      <View style={styles.inputBar}>
        <TextInput
          style={styles.input}
          placeholder={t('community.writeComment', '写评论...')}
          placeholderTextColor="#6b6b8b"
          value={commentInput}
          onChangeText={setCommentInput}
          multiline
        />
        <TouchableOpacity
          style={[styles.sendBtn, (!commentInput.trim() || submitting) && { opacity: 0.5 }]}
          onPress={handleSubmitComment}
          disabled={!commentInput.trim() || submitting}
        >
          {submitting ? (
            <ActivityIndicator color="#fff" size="small" />
          ) : (
            <Text style={styles.sendText}>{t('community.send', '发送')}</Text>
          )}
        </TouchableOpacity>
      </View>
    </KeyboardAvoidingView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e', padding: 32 },
  errorText: { color: '#EF4444', fontSize: 14, marginBottom: 16, textAlign: 'center' },
  retryBtn: { paddingVertical: 10, paddingHorizontal: 24, borderRadius: 8, backgroundColor: '#8B5CF6' },
  retryText: { color: '#fff', fontSize: 14, fontWeight: '600' },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 12, paddingTop: 56, paddingBottom: 12,
    borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a',
  },
  headerBtn: { minWidth: 72 },
  backText: { color: '#8B5CF6', fontSize: 16 },
  reportText: { color: '#EF4444', fontSize: 15, textAlign: 'right' },
  headerTitle: { color: '#e0e0ff', fontSize: 17, fontWeight: '600' },
  scroll: { padding: 16, paddingBottom: 40 },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 20,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  emotionBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  emotionText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  author: { fontSize: 12, color: '#6b6b8b' },
  content: { fontSize: 15, color: '#e0e0ff', lineHeight: 23, marginBottom: 12 },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 10 },
  tag: { backgroundColor: '#2a2a4a', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6 },
  tagText: { fontSize: 11, color: '#a0a0c0' },
  date: { fontSize: 11, color: '#6b6b8b', marginBottom: 12 },
  cardFooter: {
    flexDirection: 'row', alignItems: 'center', gap: 24,
    borderTopWidth: 0.5, borderTopColor: '#2a2a4a', paddingTop: 12,
  },
  actionBtn: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  actionIcon: { fontSize: 16 },
  actionCount: { fontSize: 13, color: '#a0a0c0' },
  sectionTitle: { fontSize: 14, fontWeight: '600', color: '#8B5CF6', marginBottom: 12 },
  emptyText: { fontSize: 13, color: '#6b6b8b', marginBottom: 16 },
  comment: {
    backgroundColor: '#16213e', borderRadius: 12, padding: 14, marginBottom: 10,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  commentHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 },
  commentAuthor: { fontSize: 12, color: '#c4b5fd' },
  commentReport: { fontSize: 12, color: '#6b6b8b' },
  commentContent: { fontSize: 14, color: '#d0d0e0', lineHeight: 20, marginBottom: 6 },
  commentDate: { fontSize: 11, color: '#6b6b8b' },
  inputBar: {
    flexDirection: 'row', alignItems: 'flex-end', gap: 8, padding: 12,
    borderTopWidth: 0.5, borderTopColor: '#2a2a4a', backgroundColor: '#1a1a2e',
  },
  input: {
    flex: 1, backgroundColor: '#16213e', borderRadius: 12, paddingHorizontal: 14, paddingVertical: 10,
    fontSize: 14, color: '#e0e0ff', borderWidth: 1, borderColor: '#2a2a4a', maxHeight: 100,
  },
  sendBtn: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingHorizontal: 18, paddingVertical: 12,
    justifyContent: 'center', alignItems: 'center',
  },
  sendText: { color: '#fff', fontSize: 14, fontWeight: '600' },
})
