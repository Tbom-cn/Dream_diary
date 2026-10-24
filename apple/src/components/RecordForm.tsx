/**
 * 记录 / 编辑梦境 —— 三步向导（与 Web 端同一套逻辑）
 *
 * - 第 1 步「情绪」：选择主导情绪与强度；
 * - 第 2 步「关键词」：最多 5 个（我的常用 / 预置分类 / 自定义）；
 * - 第 3 步「描述」：标题、语音录入、引导问题、正文、可见性。
 *
 * 第 2 步与第 3 步联动：已选关键词时，进入第 3 步按「情绪 + 强度 + 关键词」调用
 * 后端 AI 生成专属引导问题；未选关键词（或 AI 返回为空 / 请求失败）则回退到内置
 * 的通用引导问题（who / where / details / feelings）。
 *
 * - 记录模式（不传 editId）：默认「分享到社区」，提交走 POST /dreams；
 * - 编辑模式（传 editId）：进入时拉取原梦境预填，提交走 PATCH /dreams/{id}。
 *   更新仅发送表单字段，省略 fragments / source，避免覆盖后端原有片段。
 *
 * 支持两种录入方式：手动输入文字；语音录入（录音 → 后端 ASR 转写 → 填入内容）。
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, Switch,
  ScrollView, Alert, KeyboardAvoidingView, Platform, ActivityIndicator, Linking,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { dreamsApi, asrApi, tagsApi, emotionsApi, questionsApi } from '@/api/dreams'
import { EMOTIONS } from '@/types'
import type {
  DreamInput, DreamUpdateInput, DreamSource, Emotion, DreamVisibility,
  PresetTag, PresetTagCategory,
} from '@/types'
import { EMOTION_COLORS, EMOTION_LABELS } from '@/constants/config'
import {
  MAX_RECORDING_SECONDS, requestMicPermission, startRecording, stopRecording,
  cancelRecording, type RecordingResult,
} from '@/services/recorder'

/** 低于该时长的录音不做转写（音频过短无意义） */
const MIN_RECORDING_SECONDS = 2
/** 关键词上限（与 Web 端一致） */
const MAX_TAGS = 5
/** 自定义关键词最大长度（与后端 normalize_tag_names 口径一致） */
const MAX_TAG_CHARS = 40
/** 引导问题条数上限（与后端 MAX_QUESTIONS 一致） */
const MAX_GUIDED_QUESTIONS = 4
/** 情绪 / 每个关键词分类默认展示的条数 */
const EMOTION_PREVIEW_COUNT = 8
const CATEGORY_PREVIEW_COUNT = 5
/** 未选关键词时使用的通用引导问题 key */
const GENERIC_QUESTION_KEYS = ['who', 'where', 'details', 'feelings'] as const
const STEP_KEYS = ['emotion', 'keywords', 'describe'] as const
const TAG_CATEGORIES: readonly PresetTagCategory[] = ['scenario', 'entity', 'setting']

type Step = 1 | 2 | 3

function formatClock(totalSeconds: number): string {
  const m = Math.floor(totalSeconds / 60)
  const s = totalSeconds % 60
  return `${m < 10 ? '0' : ''}${m}:${s < 10 ? '0' : ''}${s}`
}

function isEmotion(value: string): value is Emotion {
  return (EMOTIONS as readonly string[]).includes(value)
}

export default function RecordForm({ editId }: { editId?: string }) {
  const { t, i18n } = useTranslation()

  // 向导状态
  const [step, setStep] = useState<Step>(1)
  const [content, setContent] = useState('')
  const [title, setTitle] = useState('')
  const [selectedEmotion, setSelectedEmotion] = useState<Emotion | null>(null)
  const [intensity, setIntensity] = useState(3)
  const [tags, setTags] = useState<string[]>([])
  const [tagInput, setTagInput] = useState('')
  const [visibility, setVisibility] = useState<DreamVisibility>('community')
  const [source, setSource] = useState<DreamSource>('manual')
  const [saving, setSaving] = useState(false)
  const [showMoreEmotions, setShowMoreEmotions] = useState(false)
  const [expandedCategories, setExpandedCategories] = useState<PresetTagCategory[]>([])
  const [loadingDream, setLoadingDream] = useState(!!editId)

  // 录音状态
  const [recording, setRecording] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [transcribing, setTranscribing] = useState(false)
  const recordingRef = useRef(false)

  // 个性化数据：我的常用关键词 / 预置标签 / 常用情绪 / 引导问题
  const [myTags, setMyTags] = useState<string[]>([])
  const [presetTags, setPresetTags] = useState<PresetTag[]>([])
  const [myEmotions, setMyEmotions] = useState<string[]>([])
  const [guidedQuestions, setGuidedQuestions] = useState<string[]>([])
  const [loadingQuestions, setLoadingQuestions] = useState(false)

  const scrollRef = useRef<ScrollView>(null)

  // 编辑模式：拉取原梦境预填表单
  useEffect(() => {
    if (!editId) return
    let cancelled = false
    const load = async () => {
      try {
        const dream = await dreamsApi.get(editId)
        if (cancelled) return
        setTitle(dream.title ?? '')
        setContent(dream.content)
        setSelectedEmotion(isEmotion(dream.emotion_primary) ? dream.emotion_primary : null)
        setIntensity(dream.emotion_intensity)
        setTags(dream.tags)
        setVisibility(dream.visibility)
        setSource(dream.source as DreamSource)
      } catch {
        if (!cancelled) {
          Alert.alert(t('common.error', '出错了'), t('common.networkError', '网络连接失败，请稍后重试'))
        }
      } finally {
        if (!cancelled) setLoadingDream(false)
      }
    }
    load()
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editId])

  // 载入常用关键词 / 预置关键词 / 常用情绪（失败静默，不阻塞记录）
  useEffect(() => {
    const loadMeta = async () => {
      try {
        const [mine, preset, emotions] = await Promise.all([
          tagsApi.mine(),
          tagsApi.preset(),
          emotionsApi.mine(),
        ])
        setMyTags(mine.tags)
        setPresetTags(preset.tags)
        setMyEmotions(emotions.emotions)
      } catch {}
    }
    loadMeta()
  }, [])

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

  // 切换步骤回到顶部，避免停留在上一步的滚动位置
  useEffect(() => {
    scrollRef.current?.scrollTo({ y: 0, animated: false })
  }, [step])

  /**
   * 是否走 AI 生成引导问题：进入第 3 步且已选关键词。
   * 只选情绪（无关键词）时直接用通用问题，不请求、不等待。
   */
  const usesAiQuestions = step === 3 && !!selectedEmotion && tags.length > 0
  const keywordsKey = tags.join('\u0000')

  // 已选关键词 → 请求后端生成专属引导问题；失败 / 返回为空时回退通用问题
  useEffect(() => {
    if (!usesAiQuestions || !selectedEmotion) {
      setGuidedQuestions([])
      setLoadingQuestions(false)
      return
    }
    let cancelled = false
    setLoadingQuestions(true)
    questionsApi
      .guided(
        { emotion_primary: selectedEmotion, emotion_intensity: intensity, keywords: tags },
        i18n.language ?? 'zh-CN',
      )
      .then((res) => {
        if (!cancelled) setGuidedQuestions(res.questions.slice(0, MAX_GUIDED_QUESTIONS))
      })
      .catch(() => {
        if (!cancelled) setGuidedQuestions([])
      })
      .finally(() => {
        if (!cancelled) setLoadingQuestions(false)
      })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [usesAiQuestions, selectedEmotion, intensity, keywordsKey, i18n.language])

  /** 展示用引导问题：优先 AI 结果，否则回退通用问题 */
  const displayedQuestions = useMemo(() => {
    if (guidedQuestions.length > 0) return guidedQuestions
    return GENERIC_QUESTION_KEYS.map((key) => t(`record.describeStep.guidedQuestions.${key}`))
  }, [guidedQuestions, t])

  const getEmotionLabel = (e: string) => {
    const lang = i18n.language ?? 'zh-CN'
    return EMOTION_LABELS[lang]?.[e] ?? EMOTION_LABELS['en-US']?.[e] ?? e
  }

  /** 关键词本地化：预置关键词命中 i18n 则翻译，自定义词回退原文 */
  const getTagLabel = (tag: string) => t(`tags.preset.${tag}`, { defaultValue: tag })

  /** 切换关键词（多选，上限 MAX_TAGS） */
  const toggleTag = (tag: string) => {
    setTags((prev) => {
      if (prev.includes(tag)) return prev.filter((item) => item !== tag)
      if (prev.length >= MAX_TAGS) {
        Alert.alert('', t('record.keywordStep.limitReached', { max: MAX_TAGS }))
        return prev
      }
      return [...prev, tag]
    })
  }

  /** 添加自定义关键词（去空白 + 转小写，与后端口径一致） */
  const handleAddCustomTag = () => {
    const trimmed = tagInput.trim().toLowerCase()
    if (!trimmed) return
    if (tags.includes(trimmed)) {
      Alert.alert('', t('record.keywordStep.duplicate'))
      return
    }
    if (tags.length >= MAX_TAGS) {
      Alert.alert('', t('record.keywordStep.limitReached', { max: MAX_TAGS }))
      return
    }
    setTags((prev) => [...prev, trimmed])
    setTagInput('')
  }

  const toggleCategory = (category: PresetTagCategory) => {
    setExpandedCategories((prev) =>
      prev.includes(category) ? prev.filter((item) => item !== category) : [...prev, category],
    )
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
      if (editId) {
        // 编辑：仅提交表单字段，省略 fragments / source 以保留后端原有数据
        const payload: DreamUpdateInput = {
          title: title.trim() || null,
          content: content.trim(),
          tags,
          emotion_primary: selectedEmotion,
          emotion_intensity: intensity,
          visibility,
        }
        await dreamsApi.update(editId, payload)
      } else {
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
      }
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
  const visibleEmotions = showMoreEmotions ? orderedEmotions : orderedEmotions.slice(0, EMOTION_PREVIEW_COUNT)

  // 预置关键词按分类分组（scenario / entity / setting）
  const groupedTags = useMemo(() => {
    const groups: Record<PresetTagCategory, string[]> = { scenario: [], entity: [], setting: [] }
    for (const tag of presetTags) {
      if (tag.category in groups) groups[tag.category].push(tag.name)
    }
    return groups
  }, [presetTags])

  // 我的常用关键词：已选中的不再展示
  const availableMyTags = myTags.filter((tag) => !tags.includes(tag))

  if (loadingDream) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color="#8B5CF6" />
      </View>
    )
  }

  // ==================== 三个步骤 ====================

  const renderEmotionStep = () => (
    <>
      <Text style={styles.stepTitle}>{t('record.emotionStep.title')}</Text>
      <Text style={styles.stepSubtitle}>{t('record.emotionStep.subtitle')}</Text>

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

      {selectedEmotion && (
        <>
          <Text style={styles.sectionTitle}>
            {t('record.emotionStep.intensity', { value: intensity })}
          </Text>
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
    </>
  )

  const renderKeywordStep = () => (
    <>
      <Text style={styles.stepTitle}>{t('record.keywordStep.title')}</Text>
      <Text style={styles.stepSubtitle}>{t('record.keywordStep.subtitle')}</Text>

      <View style={styles.keywordCountRow}>
        <Text style={styles.sectionTitle}>
          {t('record.keywordStep.selected', { current: tags.length, max: MAX_TAGS })}
        </Text>
      </View>
      {tags.length > 0 && (
        <View style={styles.tagsRow}>
          {tags.map((tag) => (
            <TouchableOpacity key={tag} style={styles.tagChip} onPress={() => toggleTag(tag)}>
              <Text style={styles.tagChipText}>{getTagLabel(tag)} ×</Text>
            </TouchableOpacity>
          ))}
        </View>
      )}

      {availableMyTags.length > 0 && (
        <View style={styles.tagGroup}>
          <Text style={styles.tagGroupLabel}>{t('record.keywordStep.myTags')}</Text>
          <View style={styles.tagSuggestRow}>
            {availableMyTags.slice(0, 10).map((tag) => (
              <TouchableOpacity key={tag} style={styles.suggestChip} onPress={() => toggleTag(tag)}>
                <Text style={styles.suggestChipText}>+ {getTagLabel(tag)}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>
      )}

      <View style={styles.tagGroup}>
        <Text style={styles.tagGroupLabel}>{t('record.keywordStep.customLabel')}</Text>
        <View style={styles.tagInputRow}>
          <TextInput
            style={[styles.input, styles.tagInput]}
            placeholder={t('record.keywordStep.customPlaceholder')}
            placeholderTextColor="#6b6b8b"
            value={tagInput}
            onChangeText={setTagInput}
            onSubmitEditing={handleAddCustomTag}
            maxLength={MAX_TAG_CHARS}
            returnKeyType="done"
          />
          <TouchableOpacity style={styles.addTagBtn} onPress={handleAddCustomTag}>
            <Text style={styles.addTagBtnText}>+</Text>
          </TouchableOpacity>
        </View>
      </View>

      {TAG_CATEGORIES.map((category) => {
        const items = groupedTags[category].filter((tag) => !tags.includes(tag))
        if (items.length === 0) return null
        const expanded = expandedCategories.includes(category)
        const visible = expanded ? items : items.slice(0, CATEGORY_PREVIEW_COUNT)
        return (
          <View key={category} style={styles.tagGroup}>
            <Text style={styles.tagGroupLabel}>
              {t(`record.keywordStep.categories.${category}`)}
            </Text>
            <View style={styles.tagSuggestRow}>
              {visible.map((tag) => (
                <TouchableOpacity key={tag} style={styles.suggestChip} onPress={() => toggleTag(tag)}>
                  <Text style={styles.suggestChipText}>+ {getTagLabel(tag)}</Text>
                </TouchableOpacity>
              ))}
            </View>
            {items.length > CATEGORY_PREVIEW_COUNT && (
              <TouchableOpacity onPress={() => toggleCategory(category)}>
                <Text style={styles.moreText}>
                  {expanded
                    ? t('record.keywordStep.less')
                    : t('record.keywordStep.more')}
                </Text>
              </TouchableOpacity>
            )}
          </View>
        )
      })}
    </>
  )

  const renderDescribeStep = () => (
    <>
      <Text style={styles.stepTitle}>{t('record.describeStep.title')}</Text>
      <Text style={styles.stepSubtitle}>{t('record.describeStep.subtitle')}</Text>

      {/* 标题 */}
      <TextInput
        style={styles.input}
        placeholder={t('dream.title', '标题（可选）')}
        placeholderTextColor="#6b6b8b"
        value={title}
        onChangeText={setTitle}
        maxLength={120}
      />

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

      {/* 引导问题：已选关键词走 AI 专属问题，未选关键词用通用问题 */}
      <View style={styles.guideCard}>
        <Text style={styles.sectionTitle}>{t('record.describeStep.guidedTitle')}</Text>
        {usesAiQuestions && loadingQuestions ? (
          <View style={styles.questions}>
            <View style={styles.questionLoadingRow}>
              <ActivityIndicator color="#8B5CF6" size="small" />
              <Text style={styles.questionLoadingText}>
                {t('record.describeStep.guidedLoading')}
              </Text>
            </View>
          </View>
        ) : (
          <>
            <Text style={styles.guideHint}>{t('record.describeStep.guidedHint')}</Text>
            <View style={styles.questions}>
              {displayedQuestions.map((question, index) => (
                <Text key={index} style={styles.questionText}>· {question}</Text>
              ))}
            </View>
          </>
        )}
      </View>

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

      {/* 可见性：紧凑开关（开 = 匿名分享到社区，关 = 仅自己可见） */}
      <View style={styles.shareRow}>
        <Switch
          value={visibility === 'community'}
          onValueChange={(on) => setVisibility(on ? 'community' : 'private')}
          trackColor={{ false: '#2a2a4a', true: '#8B5CF6' }}
          thumbColor="#fff"
          ios_backgroundColor="#2a2a4a"
          style={styles.shareSwitch}
        />
        <Text style={styles.shareLabel}>{t('record.describeStep.anonymousShare')}</Text>
      </View>
    </>
  )

  const canGoNext = step !== 1 || !!selectedEmotion

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      {/* 步骤指示器：可点击回退到已完成步骤 */}
      <View style={styles.stepBar}>
        {STEP_KEYS.map((key, index) => {
          const itemStep = (index + 1) as Step
          const active = itemStep === step
          const done = itemStep < step
          return (
            <TouchableOpacity
              key={key}
              style={styles.stepItem}
              disabled={itemStep >= step}
              onPress={() => setStep(itemStep)}
            >
              <View style={[styles.stepDot, (active || done) && styles.stepDotActive]}>
                <Text style={[styles.stepDotText, (active || done) && styles.stepDotTextActive]}>
                  {itemStep}
                </Text>
              </View>
              <Text style={[styles.stepLabel, active && styles.stepLabelActive]}>
                {t(`record.steps.${key}`)}
              </Text>
            </TouchableOpacity>
          )
        })}
      </View>

      <ScrollView
        ref={scrollRef}
        style={styles.scroll}
        contentContainerStyle={styles.scrollContent}
        keyboardShouldPersistTaps="handled"
      >
        {step === 1 && renderEmotionStep()}
        {step === 2 && renderKeywordStep()}
        {step === 3 && renderDescribeStep()}
      </ScrollView>

      {/* 底部操作栏 */}
      <View style={styles.footer}>
        {step > 1 ? (
          <TouchableOpacity
            style={styles.backBtn}
            onPress={() => setStep((prev) => (prev === 3 ? 2 : 1))}
          >
            <Text style={styles.backBtnText}>{t('record.back')}</Text>
          </TouchableOpacity>
        ) : (
          <View style={styles.footerSpacer} />
        )}
        {step < 3 ? (
          <TouchableOpacity
            style={[styles.nextBtn, !canGoNext && styles.nextBtnDisabled]}
            onPress={() => setStep((prev) => (prev === 1 ? 2 : 3))}
            disabled={!canGoNext}
          >
            <Text style={[styles.nextBtnText, !canGoNext && styles.nextBtnTextDisabled]}>
              {t('record.next')}
            </Text>
          </TouchableOpacity>
        ) : (
          <TouchableOpacity
            style={[styles.nextBtn, saving && { opacity: 0.6 }]}
            onPress={handleSave}
            disabled={saving}
          >
            {saving ? (
              <ActivityIndicator color="#fff" />
            ) : (
              <Text style={styles.nextBtnText}>{t('record.submit')}</Text>
            )}
          </TouchableOpacity>
        )}
      </View>
    </KeyboardAvoidingView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  loadingContainer: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' },
  stepBar: {
    flexDirection: 'row', justifyContent: 'space-around', alignItems: 'center',
    paddingVertical: 12, paddingHorizontal: 16, backgroundColor: '#16213e',
    borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a',
  },
  stepItem: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  stepDot: {
    width: 24, height: 24, borderRadius: 12, justifyContent: 'center', alignItems: 'center',
    backgroundColor: '#1a1a2e', borderWidth: 1, borderColor: '#2a2a4a',
  },
  stepDotActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  stepDotText: { fontSize: 12, fontWeight: '600', color: '#6b6b8b' },
  stepDotTextActive: { color: '#fff' },
  stepLabel: { fontSize: 13, color: '#6b6b8b' },
  stepLabelActive: { color: '#e0e0ff', fontWeight: '600' },
  scroll: { flex: 1 },
  scrollContent: { padding: 16, paddingBottom: 24 },
  stepTitle: { fontSize: 20, fontWeight: '700', color: '#e0e0ff' },
  stepSubtitle: { fontSize: 13, color: '#6b6b8b', marginTop: 6, marginBottom: 16, lineHeight: 19 },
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
  keywordCountRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  guideCard: { marginBottom: 12 },
  guideHint: { fontSize: 12, color: '#6b6b8b', marginBottom: 8 },
  questions: {
    backgroundColor: '#16213e', borderRadius: 12, padding: 14,
    borderWidth: 0.5, borderColor: '#2a2a4a', gap: 8,
  },
  questionText: { fontSize: 14, color: '#c4b5fd', lineHeight: 20 },
  questionLoadingRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  questionLoadingText: { fontSize: 13, color: '#a0a0c0' },
  tagGroup: { marginTop: 12 },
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
  shareRow: {
    flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', marginTop: 10,
  },
  shareSwitch: {
    transform: [{ scaleX: 0.6 }, { scaleY: 0.6 }], marginLeft: -8, marginRight: -4,
  },
  shareLabel: { color: '#6b6b8b', fontSize: 12, marginLeft: 6 },
  footer: {
    flexDirection: 'row', alignItems: 'center', gap: 12, paddingHorizontal: 16,
    paddingTop: 12, paddingBottom: 24, backgroundColor: '#16213e',
    borderTopWidth: 0.5, borderTopColor: '#2a2a4a',
  },
  footerSpacer: { flex: 1 },
  backBtn: {
    flex: 1, paddingVertical: 14, borderRadius: 12, alignItems: 'center',
    backgroundColor: 'transparent', borderWidth: 1, borderColor: '#2a2a4a',
  },
  backBtnText: { color: '#a0a0c0', fontSize: 15, fontWeight: '600' },
  nextBtn: {
    flex: 1, paddingVertical: 14, borderRadius: 12, alignItems: 'center',
    backgroundColor: '#8B5CF6',
  },
  nextBtnDisabled: { backgroundColor: '#2a2a4a' },
  nextBtnText: { color: '#fff', fontSize: 15, fontWeight: '600' },
  nextBtnTextDisabled: { color: '#6b6b8b' },
})
