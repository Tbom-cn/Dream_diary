/**
 * 梦境详情页面（含解读）
 */
import { useEffect, useRef, useState } from 'react'
import {
  View, Text, ScrollView, TouchableOpacity, StyleSheet,
  ActivityIndicator, Alert, TextInput, Linking,
} from 'react-native'
import { useLocalSearchParams, Stack } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { dreamsApi } from '@/api/dreams'
import { analysisApi, streamFollowUp, type FollowUpStream } from '@/api/analysis'
import { shareApi, safetyApi } from '@/api/stats'
import { EMOTION_COLORS, EMOTION_LABELS, LENS_TRACK_LABELS } from '@/constants/config'
import * as Clipboard from 'expo-clipboard'
import type { Dream, Analysis, SafetyReferralsResponse } from '@/types'

/** 一条追问消息（用户提问 / AI 回复） */
interface FollowUpMessage {
  role: 'user' | 'assistant'
  text: string
}

export default function DreamDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { t, i18n } = useTranslation()
  const [dream, setDream] = useState<Dream | null>(null)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [loading, setLoading] = useState(true)
  const [analysisLoading, setAnalysisLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // 多轮追问 / 满意度反馈 / 安全转介
  const [followUps, setFollowUps] = useState<FollowUpMessage[]>([])
  const [followUpText, setFollowUpText] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [feedbackSent, setFeedbackSent] = useState(false)
  const [referrals, setReferrals] = useState<SafetyReferralsResponse | null>(null)
  const [safetyDismissed, setSafetyDismissed] = useState(false)
  const streamRef = useRef<FollowUpStream | null>(null)

  const lang = i18n.language ?? 'zh-CN'

  useEffect(() => {
    loadDream()
  }, [id])

  // 离开页面时中止未完成的追问流
  useEffect(() => () => { streamRef.current?.cancel() }, [])

  const loadDream = async () => {
    try {
      setLoading(true)
      setError(null)
      setFollowUps([])
      setReferrals(null)
      setSafetyDismissed(false)
      setFeedbackSent(false)
      const data = await dreamsApi.get(id!)
      setDream(data)
      // 尝试加载解读
      try {
        const a = await analysisApi.get(id!)
        setAnalysis(a)
      } catch {}
      // 高风险梦境：拉取安全转介资源（后端仅对高风险开放，失败静默）
      if (data.is_high_risk) {
        try {
          const r = await safetyApi.referrals(data.id)
          setReferrals(r)
        } catch {}
      }
    } catch (e: any) {
      setError(e?.message ?? '加载失败')
    } finally {
      setLoading(false)
    }
  }

  const handleRequestAnalysis = async () => {
    if (!dream) return
    setAnalysisLoading(true)
    try {
      const result = await analysisApi.request(dream.id, lang)
      setAnalysis(result)
      // 轮询直到 ready 或 failed
      pollAnalysis(dream.id, result.id)
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? '发起解读失败')
      setAnalysisLoading(false)
    }
  }

  const pollAnalysis = async (dreamId: string, analysisId: string) => {
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 2000))
      try {
        const a = await analysisApi.get(dreamId)
        setAnalysis(a)
        if (a.status === 'ready' || a.status === 'failed') {
          setAnalysisLoading(false)
          return
        }
      } catch {
        setAnalysisLoading(false)
        return
      }
    }
    setAnalysisLoading(false)
  }

  const handleShare = async () => {
    if (!dream) return
    try {
      const card = await shareApi.create(dream.id, 'copy_link', undefined, lang)
      await Clipboard.setStringAsync(card.share_url)
      Alert.alert('', '分享链接已复制到剪贴板')
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? '分享失败')
    }
  }

  const handleDelete = () => {
    if (!dream) return
    Alert.alert(t('dream.delete', '删除'), t('dream.deleteConfirm', '确定删除？'), [
      { text: t('common.cancel', '取消'), style: 'cancel' },
      {
        text: t('common.delete', '删除'), style: 'destructive',
        onPress: async () => {
          try {
            await dreamsApi.delete(dream.id)
            Alert.alert('', '已删除')
          } catch {}
        },
      },
    ])
  }

  /** 发送追问：SSE 流式渲染（delta 追加 / replace 覆盖），可中途取消 */
  const handleSendFollowUp = async () => {
    const text = followUpText.trim()
    if (!text || !analysis || streaming) return
    setFollowUpText('')
    setFollowUps((prev) => [...prev, { role: 'user', text }, { role: 'assistant', text: '' }])
    setStreaming(true)

    // 更新最后一条 AI 消息：replace 覆盖，否则追加增量
    const updateAssistant = (chunk: string, replace = false) => {
      setFollowUps((prev) => {
        if (prev.length === 0) return prev
        const next = [...prev]
        const last = next[next.length - 1]
        next[next.length - 1] = { ...last, text: replace ? chunk : last.text + chunk }
        return next
      })
    }

    const stream = await streamFollowUp(
      analysis.id,
      text,
      (event) => {
        if (event.type === 'delta') {
          updateAssistant(event.text)
        } else if (event.type === 'replace') {
          updateAssistant(event.text, true)
        } else if (event.type === 'done') {
          setStreaming(false)
          streamRef.current = null
          // 追问命中安全标记：补充转介资源
          if (event.safety_flag && dream) {
            safetyApi.referrals(dream.id)
              .then((r) => { setReferrals(r); setSafetyDismissed(false) })
              .catch(() => {})
          }
        } else if (event.type === 'error') {
          setStreaming(false)
          streamRef.current = null
          Alert.alert(t('common.error', '错误'), t('analysis.followUpFailed', '追问失败，请稍后重试'))
        }
      },
      () => {
        // 预检失败（409/422/429）或网络异常
        setStreaming(false)
        streamRef.current = null
      },
    )
    streamRef.current = stream
  }

  /** 中止当前追问流 */
  const handleCancelStream = () => {
    streamRef.current?.cancel()
    streamRef.current = null
    setStreaming(false)
  }

  /** 解读满意度反馈 */
  const handleFeedback = async (helpful: boolean) => {
    if (!analysis) return
    try {
      await analysisApi.feedback(analysis.id, { helpful })
      setFeedbackSent(true)
    } catch {
      Alert.alert(t('common.error', '错误'), t('common.networkError', '网络连接失败，请稍后重试'))
    }
  }

  const getEmotionLabel = (emotion: string) => {
    return EMOTION_LABELS[lang]?.[emotion] ?? EMOTION_LABELS['en-US']?.[emotion] ?? emotion
  }

  if (loading) {
    return (
      <View style={styles.centered}>
        <ActivityIndicator size="large" color="#8B5CF6" />
      </View>
    )
  }

  if (error || !dream) {
    return (
      <View style={styles.centered}>
        <Text style={styles.errorText}>{error ?? '未找到梦境'}</Text>
        <TouchableOpacity style={styles.retryBtn} onPress={loadDream}>
          <Text style={styles.retryText}>{t('common.retry', '重试')}</Text>
        </TouchableOpacity>
      </View>
    )
  }

  return (
    <View style={styles.container}>
      <Stack.Screen options={{ title: dream.title || t('dream.myDreams', '梦境详情') }} />

      <ScrollView contentContainerStyle={styles.scroll}>
        {/* 情绪标签 */}
        <View style={styles.header}>
          <View style={[styles.emotionBadge, { backgroundColor: EMOTION_COLORS[dream.emotion_primary] ?? '#6b6b8b' }]}>
            <Text style={styles.emotionText}>{getEmotionLabel(dream.emotion_primary)}</Text>
          </View>
          <Text style={styles.intensity}>{t('dream.emotionIntensity', '强度')}: {dream.emotion_intensity}/5</Text>
        </View>

        {/* 正文 */}
        <View style={styles.card}>
          <Text style={styles.content}>{dream.content}</Text>
        </View>

        {/* 片段 */}
        {dream.fragments.length > 0 && (
          <View style={styles.card}>
            <Text style={styles.sectionTitle}>梦境片段</Text>
            {dream.fragments.map((f) => (
              <View key={f.id} style={styles.fragment}>
                <Text style={styles.fragmentText}>{f.text}</Text>
                {f.keywords.length > 0 && (
                  <View style={styles.tagsRow}>
                    {f.keywords.map((kw) => (
                      <View key={kw} style={styles.tag}><Text style={styles.tagText}>{kw}</Text></View>
                    ))}
                  </View>
                )}
              </View>
            ))}
          </View>
        )}

        {/* 标签 */}
        {dream.tags.length > 0 && (
          <View style={styles.tagsRow}>
            {dream.tags.map((tag) => (
              <View key={tag} style={styles.tag}><Text style={styles.tagText}>{tag}</Text></View>
            ))}
          </View>
        )}

        {/* 元信息 */}
        <View style={styles.meta}>
          <Text style={styles.metaText}>{new Date(dream.occurred_at).toLocaleString()}</Text>
          <Text style={styles.metaText}>{dream.source === 'voice' ? t('dream.voice', '语音') : t('dream.manual', '手动')}</Text>
          <Text style={styles.metaText}>{dream.visibility === 'community' ? t('dream.community', '社区') : t('dream.private', '私密')}</Text>
        </View>

        {/* 安全转介资源（高风险梦境 / 追问命中安全标记时出现） */}
        {referrals && !safetyDismissed && (
          <View style={styles.safetyBox}>
            <Text style={styles.safetyTitle}>{t('analysis.safetyWarning', '检测到高风险内容，提供以下资源：')}</Text>
            {referrals.referrals.map((r, i) => (
              <View key={i} style={styles.safetyItem}>
                <Text style={styles.safetyName}>{r.name}</Text>
                <Text style={styles.safetyRegion}>{r.region_label}</Text>
                <TouchableOpacity onPress={() => Linking.openURL(r.url)}>
                  <Text style={styles.safetyLink}>{r.contact}</Text>
                </TouchableOpacity>
              </View>
            ))}
            <TouchableOpacity
              style={styles.safetyAckBtn}
              onPress={async () => {
                try { await safetyApi.ackEvent(referrals.event_id) } catch {}
                setSafetyDismissed(true)
              }}
            >
              <Text style={styles.safetyAckText}>{t('common.ok', '我知道了')}</Text>
            </TouchableOpacity>
          </View>
        )}

        {/* 操作按钮 */}
        <View style={styles.actions}>
          <TouchableOpacity style={styles.actionBtn} onPress={handleShare}>
            <Text style={styles.actionBtnText}>{t('common.share', '分享')}</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.deleteBtn} onPress={handleDelete}>
            <Text style={styles.deleteBtnText}>{t('common.delete', '删除')}</Text>
          </TouchableOpacity>
        </View>

        {/* ========== 梦境解读 ========== */}
        <View style={styles.analysisSection}>
          <Text style={styles.analysisTitle}>{t('analysis.title', '梦境解读')}</Text>

          {!analysis && !analysisLoading && (
            <TouchableOpacity style={styles.analyzeBtn} onPress={handleRequestAnalysis}>
              <Text style={styles.analyzeBtnText}>{t('analysis.startAnalysis', '开始解读')}</Text>
            </TouchableOpacity>
          )}

          {analysisLoading && (
            <View style={styles.analyzingBox}>
              <ActivityIndicator color="#8B5CF6" />
              <Text style={styles.analyzingText}>{t('analysis.analyzing', 'AI 正在解读...')}</Text>
            </View>
          )}

          {analysis?.status === 'failed' && (
            <View style={styles.failedBox}>
              <Text style={styles.failedText}>{t('analysis.failed', '解读失败')}</Text>
              <TouchableOpacity onPress={handleRequestAnalysis}>
                <Text style={styles.retryLink}>{t('common.retry', '重试')}</Text>
              </TouchableOpacity>
            </View>
          )}

          {analysis?.payload && analysis.status === 'ready' && (
            <View>
              {analysis.is_stale && (
                <View style={styles.staleBanner}>
                  <Text style={styles.staleText}>{t('analysis.stale', '内容已更新，解读可能过时')}</Text>
                </View>
              )}

              {/* Disclaimer */}
              <Text style={styles.disclaimer}>{t('analysis.disclaimer', '免责声明')}</Text>

              {/* Themes */}
              <View style={styles.card}>
                <Text style={styles.sectionTitle}>{t('analysis.themes', '主题')}</Text>
                {analysis.payload.themes.map((theme, i) => (
                  <View key={i} style={styles.themeItem}>
                    <Text style={styles.themeName}>{theme.name}</Text>
                    <Text style={styles.themeSummary}>{theme.summary}</Text>
                  </View>
                ))}
              </View>

              {/* Lenses */}
              <View style={styles.card}>
                <Text style={styles.sectionTitle}>{t('analysis.lenses', '多视角分析')}</Text>
                {analysis.payload.lenses.map((lens) => (
                  <View key={lens.lens_id} style={styles.lensItem}>
                    <View style={styles.lensHeader}>
                      <Text style={styles.lensLabel}>
                        {LENS_TRACK_LABELS[lang]?.[lens.track] ?? lens.label}
                      </Text>
                      <Text style={styles.confidenceBadge}>{lens.confidence}</Text>
                    </View>
                    <Text style={styles.lensText}>{lens.hypothesis}</Text>
                  </View>
                ))}
              </View>

              {/* Symbols */}
              {analysis.payload.symbols.length > 0 && (
                <View style={styles.card}>
                  <Text style={styles.sectionTitle}>{t('analysis.symbols', '梦境符号')}</Text>
                  {analysis.payload.symbols.map((symbol, i) => (
                    <View key={i} style={styles.symbolItem}>
                      <Text style={styles.symbolName}>{symbol.name}</Text>
                      <Text style={styles.symbolMeaning}>{symbol.personal_meaning}</Text>
                    </View>
                  ))}
                </View>
              )}

              {/* Fortune */}
              {analysis.payload.fortune_hint && (
                <View style={styles.card}>
                  <Text style={styles.sectionTitle}>{t('analysis.fortune', '运势提示')}</Text>
                  {analysis.payload.fortune_hint.aspects.map((aspect, i) => (
                    <View key={i} style={styles.fortuneItem}>
                      <Text style={styles.fortuneArea}>{aspect.area}</Text>
                      <Text style={styles.fortuneHint}>{aspect.hint}</Text>
                    </View>
                  ))}
                </View>
              )}

              {/* Regenerate */}
              <TouchableOpacity
                style={styles.regenerateBtn}
                onPress={async () => {
                  setAnalysisLoading(true)
                  try {
                    const result = await analysisApi.regenerate(dream.id, lang)
                    setAnalysis(result)
                    pollAnalysis(dream.id, result.id)
                  } catch {
                    setAnalysisLoading(false)
                    Alert.alert(t('common.error', '错误'), '重新生成失败')
                  }
                }}
              >
                <Text style={styles.regenerateText}>{t('analysis.regenerate', '重新生成')}</Text>
              </TouchableOpacity>
            </View>
          )}

          {/* 满意度反馈 */}
          {analysis?.status === 'ready' && (
            <View style={styles.feedbackRow}>
              {feedbackSent ? (
                <Text style={styles.feedbackThanks}>{t('analysis.feedbackThanks', '感谢你的反馈')}</Text>
              ) : (
                <>
                  <Text style={styles.feedbackLabel}>{t('analysis.feedbackAsk', '这份解读对你有帮助吗？')}</Text>
                  <TouchableOpacity style={styles.feedbackBtn} onPress={() => handleFeedback(true)}>
                    <Text style={styles.feedbackBtnText}>👍 {t('analysis.helpful', '有帮助')}</Text>
                  </TouchableOpacity>
                  <TouchableOpacity style={styles.feedbackBtn} onPress={() => handleFeedback(false)}>
                    <Text style={styles.feedbackBtnText}>👎 {t('analysis.notHelpful', '没帮助')}</Text>
                  </TouchableOpacity>
                </>
              )}
            </View>
          )}

          {/* 多轮追问 */}
          {analysis?.status === 'ready' && (
            <View style={styles.followUpSection}>
              <Text style={styles.sectionTitle}>{t('analysis.followUp', '追问')}</Text>
              {followUps.map((msg, i) => (
                <View
                  key={i}
                  style={msg.role === 'user' ? styles.userBubble : styles.assistantBubble}
                >
                  <Text style={msg.role === 'user' ? styles.userBubbleText : styles.assistantBubbleText}>
                    {msg.text || (streaming && i === followUps.length - 1 ? '…' : '')}
                  </Text>
                </View>
              ))}
              <View style={styles.followUpInputRow}>
                <TextInput
                  style={styles.followUpInput}
                  placeholder={t('analysis.followUpPlaceholder', '对解读有什么疑问？')}
                  placeholderTextColor="#6b6b8b"
                  value={followUpText}
                  onChangeText={setFollowUpText}
                  editable={!streaming}
                  multiline
                />
                {streaming ? (
                  <TouchableOpacity style={styles.followUpBtn} onPress={handleCancelStream}>
                    <Text style={styles.followUpBtnText}>{t('common.cancel', '取消')}</Text>
                  </TouchableOpacity>
                ) : (
                  <TouchableOpacity
                    style={[styles.followUpBtn, !followUpText.trim() && { opacity: 0.5 }]}
                    onPress={handleSendFollowUp}
                    disabled={!followUpText.trim()}
                  >
                    <Text style={styles.followUpBtnText}>{t('analysis.send', '发送')}</Text>
                  </TouchableOpacity>
                )}
              </View>
            </View>
          )}
        </View>
      </ScrollView>
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' },
  scroll: { padding: 16, paddingBottom: 40 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 },
  emotionBadge: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 10 },
  emotionText: { color: '#fff', fontSize: 14, fontWeight: '600' },
  intensity: { fontSize: 13, color: '#a0a0c0' },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  content: { fontSize: 15, color: '#e0e0ff', lineHeight: 24 },
  sectionTitle: { fontSize: 14, fontWeight: '600', color: '#8B5CF6', marginBottom: 12 },
  fragment: { marginBottom: 12, paddingBottom: 12, borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a' },
  fragmentText: { fontSize: 14, color: '#d0d0e0', lineHeight: 20, marginBottom: 6 },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 12 },
  tag: { backgroundColor: '#2a2a4a', paddingHorizontal: 10, paddingVertical: 4, borderRadius: 8 },
  tagText: { fontSize: 12, color: '#a0a0c0' },
  meta: { flexDirection: 'row', gap: 12, marginBottom: 20 },
  metaText: { fontSize: 12, color: '#6b6b8b' },
  actions: { flexDirection: 'row', gap: 12, marginBottom: 24 },
  actionBtn: {
    flex: 1, backgroundColor: '#8B5CF6', paddingVertical: 12,
    borderRadius: 10, alignItems: 'center',
  },
  actionBtnText: { color: '#fff', fontSize: 14, fontWeight: '600' },
  deleteBtn: {
    flex: 1, backgroundColor: 'transparent', paddingVertical: 12,
    borderRadius: 10, alignItems: 'center', borderWidth: 1, borderColor: '#EF4444',
  },
  deleteBtnText: { color: '#EF4444', fontSize: 14, fontWeight: '600' },
  analysisSection: { marginTop: 8 },
  analysisTitle: { fontSize: 18, fontWeight: '600', color: '#e0e0ff', marginBottom: 16, textAlign: 'center' },
  analyzeBtn: {
    backgroundColor: '#8B5CF6', paddingVertical: 14, borderRadius: 12,
    alignItems: 'center', marginBottom: 16,
  },
  analyzeBtnText: { color: '#fff', fontSize: 15, fontWeight: '600' },
  analyzingBox: { alignItems: 'center', padding: 24, gap: 12 },
  analyzingText: { color: '#a0a0c0', fontSize: 14 },
  failedBox: { alignItems: 'center', padding: 24, gap: 8 },
  failedText: { color: '#EF4444', fontSize: 14 },
  retryLink: { color: '#8B5CF6', fontSize: 14, fontWeight: '600' },
  staleBanner: {
    backgroundColor: '#F59E0B20', padding: 10, borderRadius: 8, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#F59E0B40',
  },
  staleText: { color: '#F59E0B', fontSize: 12, textAlign: 'center' },
  disclaimer: { fontSize: 11, color: '#6b6b8b', textAlign: 'center', marginBottom: 12, lineHeight: 16 },
  themeItem: { marginBottom: 10 },
  themeName: { fontSize: 14, fontWeight: '600', color: '#e0e0ff', marginBottom: 4 },
  themeSummary: { fontSize: 13, color: '#a0a0c0', lineHeight: 18 },
  lensItem: { marginBottom: 12, paddingBottom: 12, borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a' },
  lensHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 },
  lensLabel: { fontSize: 13, fontWeight: '600', color: '#c4b5fd' },
  confidenceBadge: {
    fontSize: 10, color: '#a0a0c0', backgroundColor: '#2a2a4a',
    paddingHorizontal: 6, paddingVertical: 2, borderRadius: 4,
  },
  lensText: { fontSize: 13, color: '#d0d0e0', lineHeight: 19 },
  symbolItem: { marginBottom: 8 },
  symbolName: { fontSize: 14, fontWeight: '600', color: '#e0e0ff', marginBottom: 2 },
  symbolMeaning: { fontSize: 13, color: '#a0a0c0', lineHeight: 18 },
  fortuneItem: { marginBottom: 8 },
  fortuneArea: { fontSize: 12, fontWeight: '600', color: '#c4b5fd', marginBottom: 2 },
  fortuneHint: { fontSize: 13, color: '#d0d0e0', lineHeight: 18 },
  regenerateBtn: {
    alignSelf: 'center', marginTop: 16, paddingVertical: 10, paddingHorizontal: 24,
    borderRadius: 8, borderWidth: 1, borderColor: '#8B5CF6',
  },
  regenerateText: { color: '#8B5CF6', fontSize: 14, fontWeight: '500' },
  errorText: { color: '#EF4444', fontSize: 14, marginBottom: 16 },
  retryBtn: {
    paddingVertical: 10, paddingHorizontal: 24, borderRadius: 8,
    backgroundColor: '#8B5CF6',
  },
  retryText: { color: '#fff', fontSize: 14, fontWeight: '600' },
  safetyBox: {
    backgroundColor: '#EF444415', borderRadius: 12, padding: 14, marginBottom: 16,
    borderWidth: 0.5, borderColor: '#EF444440',
  },
  safetyTitle: { fontSize: 13, fontWeight: '600', color: '#EF4444', marginBottom: 10, lineHeight: 19 },
  safetyItem: { marginBottom: 10 },
  safetyName: { fontSize: 14, fontWeight: '600', color: '#e0e0ff', marginBottom: 2 },
  safetyRegion: { fontSize: 11, color: '#6b6b8b', marginBottom: 2 },
  safetyLink: { fontSize: 13, color: '#8B5CF6', textDecorationLine: 'underline' },
  safetyAckBtn: {
    marginTop: 4, alignSelf: 'flex-start', paddingVertical: 8, paddingHorizontal: 18,
    borderRadius: 8, backgroundColor: '#EF4444',
  },
  safetyAckText: { color: '#fff', fontSize: 13, fontWeight: '600' },
  feedbackRow: {
    flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 10, marginTop: 16,
  },
  feedbackLabel: { fontSize: 13, color: '#a0a0c0' },
  feedbackThanks: { fontSize: 13, color: '#8B5CF6', fontWeight: '600' },
  feedbackBtn: {
    paddingVertical: 6, paddingHorizontal: 14, borderRadius: 8,
    backgroundColor: '#16213e', borderWidth: 1, borderColor: '#2a2a4a',
  },
  feedbackBtnText: { fontSize: 13, color: '#d0d0e0' },
  followUpSection: { marginTop: 24 },
  userBubble: {
    alignSelf: 'flex-end', maxWidth: '85%', backgroundColor: '#8B5CF6',
    borderRadius: 12, paddingVertical: 10, paddingHorizontal: 14, marginBottom: 10,
  },
  userBubbleText: { fontSize: 14, color: '#fff', lineHeight: 20 },
  assistantBubble: {
    alignSelf: 'flex-start', maxWidth: '85%', backgroundColor: '#16213e',
    borderRadius: 12, paddingVertical: 10, paddingHorizontal: 14, marginBottom: 10,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  assistantBubbleText: { fontSize: 14, color: '#e0e0ff', lineHeight: 21 },
  followUpInputRow: { flexDirection: 'row', alignItems: 'flex-end', gap: 8 },
  followUpInput: {
    flex: 1, backgroundColor: '#16213e', borderRadius: 12, paddingHorizontal: 14,
    paddingVertical: 12, fontSize: 15, color: '#e0e0ff', maxHeight: 120,
    borderWidth: 1, borderColor: '#2a2a4a',
  },
  followUpBtn: {
    paddingVertical: 12, paddingHorizontal: 20, borderRadius: 12, backgroundColor: '#8B5CF6',
  },
  followUpBtnText: { color: '#fff', fontSize: 14, fontWeight: '600' },
})