/**
 * 记录梦境页面
 *
 * 支持两种录入方式：
 * - 手动输入文字；
 * - 语音录入：录音 → 上传后端 ASR 转写 → 自动填入「梦境内容」，来源标记为 voice。
 */
import { useEffect, useRef, useState } from 'react'
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet,
  ScrollView, Alert, KeyboardAvoidingView, Platform, ActivityIndicator, Linking,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { dreamsApi, asrApi, tagsApi, emotionsApi, questionsApi } from '@/api/dreams'
import { EMOTIONS } from '@/types'
import type { DreamInput, DreamSource, Emotion, DreamVisibility } from '@/types'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import {
  MAX_RECORDING_SECONDS, requestMicPermission, startRecording, stopRecording,
  cancelRecording, type RecordingResult,
} from '@/services/recorder'

/** 低于该时长的录音不做转写（音频过短无意义） */
const MIN_RECORDING_SECONDS = 2

function formatClock(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60)
  const s = totalSeconds % 60
  return `${m < 10 ? '0' : ''}${m}:${s < 10 ? '0' : ''}${s}`
}

export default function RecordScreen() {
  const { t, i18n } = useTranslation()

  const [content, setContent] = useState('')
  const [title, setTitle] = useState('')
  const [selectedEmotion, setSelectedEmotion] = useState<Emotion | null>(null)
  const [intensity, setIntensity] = useState(3)
  const [tags, setTags] = useState<string[]>([])
  const [tagInput, setTagInput] = useState('')
  const [visibility, setVisibility] = useState<DreamVisibility>('private')
  const [source, setSource] = useState<DreamSource>('manual')
  const [saving, setSaving] = useState(false)
  const [showMoreEmotions, setShowMoreEmotions] = useState(false)

  // 录音状态
  const [recording, setRecording] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [transcribing, setTranscribing] = useState(false)
  const recordingRef = useRef(false)

  // 个性化推荐：我的常用标签 / 预设标签 / 内容推荐标签 / 引导问题
  const [myTags, setMyTags] = useState<string[]>([])
  const [presetTags, setPresetTags] = useState<string[]>([])
  const [suggestedTags, setSuggestedTags] = useState<string[]>([])
  const [myEmotions, setMyEmotions] = useState<string[]>([])
  const [guidedQuestions, setGuidedQuestions] = useState<string[]>([])
  const [loadingQuestions, setLoadingQuestions] = useState(false)
  const suggestTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // 载入常用标签 / 预设标签 / 常用情绪（失败静默，不阻塞记录）
  useEffect(() => {
    const loadMeta = async () => {
      try {
        const [mine, preset, emotions] = await Promise.all([
          tagsApi.mine(),
          tagsApi.preset(),
          emotionsApi.mine(),
        ])
        setMyTags(mine.tags)
        setPresetTags(preset.tags.map((tag) => tag.name))
        setMyEmotions(emotions.emotions)
      } catch {}
    }
    loadMeta()
  }, [])

  // 根据梦境内容向后端请求标签建议（输入停顿 800ms 后触发）
  useEffect(() => {
    if (suggestTimer.current) clearTimeout(suggestTimer.current)
    const text = content.trim()
    if (text.length < 4) {
      setSuggestedTags([])
      return
    }
    suggestTimer.current = setTimeout(async () => {
      try {
        const res = await tagsApi.suggest(text)
        setSuggestedTags(res.tags)
      } catch {}
    }, 800)
    return () => {
      if (suggestTimer.current) clearTimeout(suggestTimer.current)
    }
  }, [content])

  // 录音计时
  useEffect(() => {
    if (!recording) return
    const timer = setInterval(() => setElapsed((v) => v + 1), 1000)
    return () => clearInterval(timer)
  }, [recording])

  // 离开页面时释放录音资源
  useEffect(() => () => {
    if (recordingRef.current) cancelRecording()
  }, [])

  const getEmotionLabel = (e: string) => {
    const lang = i18n.language ?? 'zh-CN'
    return EMOTION_LABELS[lang]?.[e] ?? EMOTION_LABELS['en-US']?.[e] ?? e
  }

  const handleAddTag = () => {
    const trimmed = tagInput.trim()
    if (trimmed && !tags.includes(trimmed) && tags.length < 10) {
      setTags([...tags, trimmed])
      setTagInput('')
    }
  }

  const handleRemoveTag = (tag: string) => {
    setTags(tags.filter((t) => t !== tag))
  }

  /** 添加标签（去重、上限 10 个） */
  const addTag = (tag: string) => {
    const trimmed = tag.trim()
    if (trimmed && !tags.includes(trimmed) && tags.length < 10) {
      setTags((prev) => [...prev, trimmed])
    }
  }

  /** 向后端请求引导问题（基于已选情绪 / 强度 / 标签） */
  const handleGetQuestions = async () => {
    if (!selectedEmotion) {
      Alert.alert('', t('dream.emotionRequired', '请选择主要情绪'))
      return
    }
    setLoadingQuestions(true)
    try {
      const res = await questionsApi.guided(
        { emotion_primary: selectedEmotion, emotion_intensity: intensity, keywords: tags },
        i18n.language ?? 'zh-CN',
      )
      setGuidedQuestions(res.questions)
    } catch {
      Alert.alert(t('common.error', '出错了'), t('common.networkError', '网络连接失败，请稍后重试'))
    } finally {
      setLoadingQuestions(false)
    }
  }

  // ==================== 语音录入 ====================

  const handleStartRecording = async () => {
    if (recordingRef.current || transcribing) return

    const granted = await requestMicPermission()
    if (!granted) {
      Alert.alert(t('dream.voiceRecord', '语音记录'), t('dream.micPermission'), [
        { text: t('common.cancel', '取消'), style: 'cancel' },
        {
          text: t('notifications.openSettings', '前往系统设置'),
          onPress: () => { Linking.openSettings() },
        },
      ])
      return
    }

    try {
      await startRecording()
    } catch {
      Alert.alert(t('common.error', '出错了'), t('dream.recordFailed', '录音失败，请重试'))
      return
    }

    recordingRef.current = true
    setElapsed(0)
    setRecording(true)
  }

  const handleStopRecording = async () => {
    if (!recordingRef.current) return
    recordingRef.current = false
    setRecording(false)

    let result: RecordingResult
    try {
      result = await stopRecording()
    } catch {
      Alert.alert(t('common.error', '出错了'), t('dream.recordFailed', '录音失败，请重试'))
      return
    }

    if (result.durationSec < MIN_RECORDING_SECONDS) {
      Alert.alert('', t('dream.recordTooShort', '录音时间太短'))
      return
    }

    setTranscribing(true)
    try {
      const { transcript } = await asrApi.transcribe(result.uri, result.durationSec)
      const text = transcript.trim()
      if (text) {
        setContent((prev) => (prev.trim() ? `${prev.trim()}\n${text}` : text))
        setSource('voice')
        Alert.alert('', t('dream.voiceFilled', '已将语音转写内容填入梦境描述'))
      }
    } catch {
      Alert.alert(t('common.error', '出错了'), t('dream.transcribeFailed', '语音转写失败，请重试'))
    } finally {
      setTranscribing(false)
    }
  }

  // 达到最长时长后自动停止
  useEffect(() => {
    if (recording && elapsed >= MAX_RECORDING_SECONDS) {
      handleStopRecording()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recording, elapsed])

  // ==================== 保存 ====================

  const handleSave = async () => {
    if (!content.trim()) {
      Alert.alert('', t('dream.contentRequired', '请输入梦境内容'))
      return
    }
    if (!selectedEmotion) {
      Alert.alert('', t('dream.emotionRequired', '请选择主要情绪'))
      return
    }
    if (recordingRef.current) {
      Alert.alert('', t('dream.stopRecording', '停止录音'))
      return
    }

    setSaving(true)
    try {
      const payload: DreamInput = {
        content: content.trim(),
        title: title.trim() || null,
        tags,
        emotion_primary: selectedEmotion,
        emotion_intensity: intensity,
        source,
        visibility,
      }
      await dreamsApi.create(payload)
      Alert.alert('', t('dream.saved', '保存成功'), [
        { text: t('common.ok', '确定'), onPress: () => router.back() },
      ])
    } catch (e: any) {
      Alert.alert(t('common.error', '错误'), e?.message ?? t('common.networkError', '保存失败'))
    } finally {
      setSaving(false)
    }
  }

  // 常用情绪优先展示：我的常用情绪在前，其余按默认顺序
  const orderedEmotions = myEmotions.length
    ? [
        ...EMOTIONS.filter((e) => myEmotions.includes(e)),
        ...EMOTIONS.filter((e) => !myEmotions.includes(e)),
      ]
    : EMOTIONS
  const visibleEmotions = showMoreEmotions ? orderedEmotions : orderedEmotions.slice(0, 8)

  // 标签建议分组：推荐标签 / 我的常用标签 / 预设标签（已选中的不再重复展示）
  const tagGroups: { label: string; items: string[] }[] = [
    { label: t('dream.suggestedTags', '推荐标签'), items: suggestedTags },
    { label: t('dream.myTags', '我的常用标签'), items: myTags.slice(0, 10) },
    { label: t('dream.presetTags', '预设标签'), items: presetTags.slice(0, 12) },
  ].map((group) => ({ ...group, items: group.items.filter((tag) => !tags.includes(tag)) }))

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView style={styles.scroll} contentContainerStyle={styles.scrollContent} keyboardShouldPersistTaps="handled">
        {/* 语音录入 */}
        <View style={styles.voiceCard}>
          <View style={styles.voiceHeader}>
            <Text style={styles.voiceTitle}>🎙️ {t('dream.voiceRecord', '语音记录')}</Text>
            <Text style={styles.voiceTimer}>
              {formatClock(elapsed)} / {formatClock(MAX_RECORDING_SECONDS)}
            </Text>
          </View>
          <Text style={styles.voiceHint}>
            {recording ? t('dream.stopRecording', '停止录音') : t('dream.voiceHint', '用语音描述你的梦境')}
          </Text>
          <TouchableOpacity
            style={[styles.voiceBtn, recording && styles.voiceBtnRecording, transcribing && { opacity: 0.6 }]}
            onPress={recording ? handleStopRecording : handleStartRecording}
            disabled={transcribing}
          >
            {transcribing ? (
              <View style={styles.voiceBtnInner}>
                <ActivityIndicator color="#fff" size="small" />
                <Text style={styles.voiceBtnText}>{t('dream.transcribing', '转写中...')}</Text>
              </View>
            ) : (
              <Text style={styles.voiceBtnText}>
                {recording ? `■ ${t('dream.stopRecording', '停止录音')}` : `● ${t('dream.startRecording', '开始录音')}`}
              </Text>
            )}
          </TouchableOpacity>
        </View>

        {/* 标题 */}
        <TextInput
          style={styles.input}
          placeholder={t('dream.title', '标题（可选）')}
          placeholderTextColor="#6b6b8b"
          value={title}
          onChangeText={setTitle}
        />

        {/* 梦境内容 */}
        <View style={styles.contentLabelRow}>
          <Text style={styles.sectionTitle}>{t('dream.content', '梦境内容')}</Text>
          <Text style={styles.sourceBadge}>
            {t('dream.source', '来源')}: {source === 'voice' ? t('dream.voice', '语音录入') : t('dream.manual', '手动输入')}
          </Text>
        </View>
        <TextInput
          style={[styles.input, styles.contentInput]}
          placeholder={t('dream.contentPlaceholder', '描述你的梦境...')}
          placeholderTextColor="#6b6b8b"
          multiline
          textAlignVertical="top"
          value={content}
          onChangeText={setContent}
        />

        {/* 情绪选择 */}
        <Text style={styles.sectionTitle}>{t('dream.emotion', '主要情绪')}</Text>
        <View style={styles.emotionGrid}>
          {visibleEmotions.map((emotion) => (
            <TouchableOpacity
              key={emotion}
              style={[
                styles.emotionChip,
                { borderColor: EMOTION_COLORS[emotion] ?? '#6b6b8b' },
                selectedEmotion === emotion && { backgroundColor: EMOTION_COLORS[emotion] ?? '#8B5CF6' },
              ]}
              onPress={() => setSelectedEmotion(emotion)}
            >
              <Text style={[styles.emotionChipText, selectedEmotion === emotion && { color: '#fff' }]}>
                {getEmotionLabel(emotion)}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
        <TouchableOpacity onPress={() => setShowMoreEmotions(!showMoreEmotions)}>
          <Text style={styles.moreText}>
            {showMoreEmotions ? t('common.close', '收起') : t('dream.moreEmotions', '更多情绪...')}
          </Text>
        </TouchableOpacity>

        {/* 情绪强度 */}
        {selectedEmotion && (
          <>
            <Text style={styles.sectionTitle}>{t('dream.emotionIntensity', '强度')}: {intensity}/5</Text>
            <View style={styles.intensityRow}>
              {[1, 2, 3, 4, 5].map((v) => (
                <TouchableOpacity
                  key={v}
                  style={[styles.intensityDot, v <= intensity && styles.intensityActive]}
                  onPress={() => setIntensity(v)}
                >
                  <Text style={[styles.intensityDotText, v <= intensity && { color: '#fff' }]}>{v}</Text>
                </TouchableOpacity>
              ))}
            </View>
          </>
        )}

        {/* 引导问题 */}
        {selectedEmotion && (
          <View style={styles.guideCard}>
            <TouchableOpacity
              style={[styles.guideBtn, loadingQuestions && { opacity: 0.6 }]}
              onPress={handleGetQuestions}
              disabled={loadingQuestions}
            >
              {loadingQuestions ? (
                <ActivityIndicator color="#8B5CF6" size="small" />
              ) : (
                <Text style={styles.guideBtnText}>{t('dream.getQuestions', '获取引导问题')}</Text>
              )}
            </TouchableOpacity>
            {guidedQuestions.length > 0 && (
              <View style={styles.questions}>
                {guidedQuestions.map((q, i) => (
                  <Text key={i} style={styles.questionText}>· {q}</Text>
                ))}
              </View>
            )}
          </View>
        )}

        {/* 标签 */}
        <Text style={styles.sectionTitle}>{t('dream.tags', '标签')}</Text>
        <View style={styles.tagInputRow}>
          <TextInput
            style={[styles.input, styles.tagInput]}
            placeholder={t('dream.addTag', '添加标签')}
            placeholderTextColor="#6b6b8b"
            value={tagInput}
            onChangeText={setTagInput}
            onSubmitEditing={handleAddTag}
            returnKeyType="done"
          />
          <TouchableOpacity style={styles.addTagBtn} onPress={handleAddTag}>
            <Text style={styles.addTagBtnText}>+</Text>
          </TouchableOpacity>
        </View>
        {tags.length > 0 && (
          <View style={styles.tagsRow}>
            {tags.map((tag) => (
              <TouchableOpacity key={tag} style={styles.tagChip} onPress={() => handleRemoveTag(tag)}>
                <Text style={styles.tagChipText}>{tag} ×</Text>
              </TouchableOpacity>
            ))}
          </View>
        )}

        {/* 标签建议：推荐 / 我的常用 / 预设 */}
        {tagGroups.map((group) =>
          group.items.length > 0 ? (
            <View key={group.label} style={styles.tagGroup}>
              <Text style={styles.tagGroupLabel}>{group.label}</Text>
              <View style={styles.tagSuggestRow}>
                {group.items.map((tag) => (
                  <TouchableOpacity key={tag} style={styles.suggestChip} onPress={() => addTag(tag)}>
                    <Text style={styles.suggestChipText}>+ {tag}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            </View>
          ) : null,
        )}

        {/* 可见性 */}
        <Text style={styles.sectionTitle}>{t('dream.visibility', '可见性')}</Text>
        <View style={styles.visibilityRow}>
          <TouchableOpacity
            style={[styles.visibilityBtn, visibility === 'private' && styles.visibilityActive]}
            onPress={() => setVisibility('private')}
          >
            <Text style={[styles.visibilityText, visibility === 'private' && { color: '#fff' }]}>
              {t('dream.private', '仅自己')}
            </Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.visibilityBtn, visibility === 'community' && styles.visibilityActive]}
            onPress={() => setVisibility('community')}
          >
            <Text style={[styles.visibilityText, visibility === 'community' && { color: '#fff' }]}>
              {t('dream.community', '社区')}
            </Text>
          </TouchableOpacity>
        </View>

        {/* 保存按钮 */}
        <TouchableOpacity
          style={[styles.saveBtn, saving && { opacity: 0.6 }]}
          onPress={handleSave}
          disabled={saving}
        >
          {saving ? (
            <ActivityIndicator color="#fff" />
          ) : (
            <Text style={styles.saveBtnText}>{t('dream.save', '保存梦境')}</Text>
          )}
        </TouchableOpacity>
      </ScrollView>
    </KeyboardAvoidingView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  scroll: { flex: 1 },
  scrollContent: { padding: 16, paddingBottom: 40 },
  voiceCard: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 16,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  voiceHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  voiceTitle: { fontSize: 15, fontWeight: '600', color: '#e0e0ff' },
  voiceTimer: { fontSize: 13, color: '#8B5CF6', fontVariant: ['tabular-nums'] },
  voiceHint: { fontSize: 12, color: '#6b6b8b', marginTop: 6, marginBottom: 12 },
  voiceBtn: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 14, alignItems: 'center',
  },
  voiceBtnRecording: { backgroundColor: '#EF4444' },
  voiceBtnInner: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  voiceBtnText: { color: '#fff', fontSize: 15, fontWeight: '600' },
  input: {
    backgroundColor: '#16213e', borderRadius: 12, paddingHorizontal: 16, paddingVertical: 14,
    fontSize: 16, color: '#e0e0ff', borderWidth: 1, borderColor: '#2a2a4a', marginBottom: 12,
  },
  contentInput: { minHeight: 150 },
  contentLabelRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  sourceBadge: { fontSize: 11, color: '#6b6b8b', marginBottom: 10 },
  sectionTitle: { fontSize: 14, fontWeight: '600', color: '#a0a0c0', marginBottom: 10, marginTop: 8 },
  emotionGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  emotionChip: {
    paddingHorizontal: 12, paddingVertical: 6, borderRadius: 8,
    borderWidth: 1, backgroundColor: 'transparent',
  },
  emotionChipText: { fontSize: 13, color: '#d0d0e0' },
  moreText: { color: '#8B5CF6', fontSize: 13, marginTop: 8, textAlign: 'center' },
  guideCard: { marginBottom: 12 },
  guideBtn: {
    borderRadius: 12, paddingVertical: 12, alignItems: 'center',
    backgroundColor: '#16213e', borderWidth: 1, borderColor: '#8B5CF6',
  },
  guideBtnText: { color: '#8B5CF6', fontSize: 14, fontWeight: '600' },
  questions: {
    marginTop: 10, backgroundColor: '#16213e', borderRadius: 12, padding: 14,
    borderWidth: 0.5, borderColor: '#2a2a4a', gap: 8,
  },
  questionText: { fontSize: 14, color: '#c4b5fd', lineHeight: 20 },
  tagGroup: { marginTop: 10 },
  tagGroupLabel: { fontSize: 12, color: '#6b6b8b', marginBottom: 6 },
  tagSuggestRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  suggestChip: {
    paddingHorizontal: 12, paddingVertical: 6, borderRadius: 8,
    backgroundColor: 'transparent', borderWidth: 1, borderColor: '#2a2a4a',
  },
  suggestChipText: { color: '#a0a0c0', fontSize: 13 },
  intensityRow: { flexDirection: 'row', gap: 12, justifyContent: 'center', marginBottom: 12 },
  intensityDot: {
    width: 40, height: 40, borderRadius: 20, justifyContent: 'center', alignItems: 'center',
    backgroundColor: '#16213e', borderWidth: 1, borderColor: '#2a2a4a',
  },
  intensityActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  intensityDotText: { fontSize: 16, fontWeight: '600', color: '#6b6b8b' },
  tagInputRow: { flexDirection: 'row', gap: 8 },
  tagInput: { flex: 1, marginBottom: 0 },
  addTagBtn: {
    width: 48, height: 48, borderRadius: 12, backgroundColor: '#8B5CF6',
    justifyContent: 'center', alignItems: 'center',
  },
  addTagBtnText: { color: '#fff', fontSize: 24, fontWeight: '600' },
  tagsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 10, marginBottom: 8 },
  tagChip: { backgroundColor: '#2a2a4a', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 8 },
  tagChipText: { color: '#a0a0c0', fontSize: 13 },
  visibilityRow: { flexDirection: 'row', gap: 12 },
  visibilityBtn: {
    flex: 1, paddingVertical: 12, borderRadius: 12, alignItems: 'center',
    backgroundColor: '#16213e', borderWidth: 1, borderColor: '#2a2a4a',
  },
  visibilityActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  visibilityText: { color: '#a0a0c0', fontSize: 14, fontWeight: '500' },
  saveBtn: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16,
    alignItems: 'center', marginTop: 24,
  },
  saveBtnText: { color: '#fff', fontSize: 16, fontWeight: '600' },
})
