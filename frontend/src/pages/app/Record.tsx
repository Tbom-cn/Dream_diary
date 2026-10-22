/**
 * 记录向导页（/app/record，受保护路由）：
 * - 三步流程：情绪（含强度）→ 关键词（预设标签云，最多 5 个）→ 描述（标题/正文/语音）；
 * - 语音录制：getUserMedia + Web Audio 采集 16k 单声道 PCM，结束后在本地编码为
 *   WAV（Volcengine 极速版不支持 webm），最长 5 分钟自动停止；随后把
 *   FormData(file, duration_sec) 提交 /api/v1/asr/transcribe，transcript 追加进正文（仍可编辑）；
 * - 埋点：进入页面 track('record_start', { entry })，提交成功 track('record_submit', {...})；
 * - 入口来源取 ?entry=manual|voice（默认 manual）；描述步骤的引导问题由后端 AI 依据所选
 *   情绪/关键词综合分析生成，只选情绪（无关键词）时回退通用引导问题；
 * - 编辑模式：?edit=<dreamId> 拉取已有梦境并预填三步表单，提交改为 PATCH /dreams/{id}
 *   （fragments / tags 全量替换；不发送 source），保存成功后回仪表盘；
 * - 保存结果（里程碑 5 安全链路）：is_high_risk 时展示危机转介卡片（Got it → ack），
 *   请求 community 却被服务端强制改为 private（PII 过滤）时展示提示；
 *   两种情况停留本页展示保存结果面板，其余情况保存后直接回仪表盘。
 */
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, ackSafetyEvent, createDream, ensureFreshSession, getDream, getGuidedQuestions, getMyEmotions, getMyTags, getPresetTags, getSafetyReferrals, referralCountry, transcribeAudio, updateDream } from '@/lib/api'
import { track } from '@/lib/tracking'
import { EMOTIONS } from '@/types'
import type {
  Dream,
  DreamFragmentInput,
  DreamInput,
  DreamSource,
  DreamUpdateInput,
  Emotion,
  PresetTagCategory,
} from '@/types'

/** 关键词上限（服务端约定最多 5 个） */
const MAX_TAGS = 5
/** 每个分类默认展示的关键词数量，超出部分折叠到「更多」 */
const CATEGORY_PREVIEW_COUNT = 5
/** 第 1 步默认展示的情绪数量（桌面端 4 列正好两行） */
const EMOTION_PREVIEW_COUNT = 8
/** 第 3 步引导问题展示上限 */
const MAX_GUIDED_QUESTIONS = 4
/** 录音时长上限（秒），到时自动停止 */
const MAX_RECORD_SECONDS = 300
/** 片段数量上限（与服务端 DreamCreate.fragments max_length 一致） */
const MAX_FRAGMENTS = 20
/** 单个片段文本上限（与服务端 _FRAGMENT_MAX_CHARS 一致） */
const FRAGMENT_MAX_CHARS = 500
/** 单个片段关键词上限（与服务端 FragmentIn.keywords max_length 一致） */
const MAX_FRAGMENT_KEYWORDS = 5

/** 片段编辑器内的草稿（尚未提交，提交时映射为 DreamFragmentInput） */
interface FragmentDraft {
  text: string
  keywords: string[]
}

/** 三步向导定义（index 用于步骤指示器回退与高亮） */
const STEPS: ReadonlyArray<{ index: 1 | 2 | 3; key: string }> = [
  { index: 1, key: 'record.steps.emotion' },
  { index: 2, key: 'record.steps.keywords' },
  { index: 3, key: 'record.steps.describe' },
]

/** 语音录制状态机 */
type VoiceStatus = 'idle' | 'recording' | 'transcribing'

/** 录音计时显示（mm:ss） */
function formatRecordTime(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

/** 解析 ?entry= 查询参数：仅允许 voice，其余回退 manual */
function parseEntry(raw: string | null): DreamSource {
  if (raw === 'voice') return raw
  return 'manual'
}

/** 录音采样率（火山引擎极速版要求 16k） */
const RECORD_SAMPLE_RATE = 16000

/** Web Audio 构造器：优先标准 AudioContext，回退 webkit 前缀（旧 Safari） */
type AudioContextConstructor = new (options?: AudioContextOptions) => AudioContext
const AudioContextCtor: AudioContextConstructor | undefined =
  typeof window === 'undefined'
    ? undefined
    : (window.AudioContext ??
      (window as unknown as { webkitAudioContext?: AudioContextConstructor }).webkitAudioContext)

/** Float32 PCM 编码为 16bit 单声道 WAV（服务端按 content_type=audio/wav 转写） */
function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const bytesPerSample = 2
  const buffer = new ArrayBuffer(44 + samples.length * bytesPerSample)
  const view = new DataView(buffer)
  const writeString = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i += 1) view.setUint8(offset + i, value.charCodeAt(i))
  }
  writeString(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * bytesPerSample, true)
  writeString(8, 'WAVE')
  writeString(12, 'fmt ')
  view.setUint32(16, 16, true) // fmt 块大小
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // 单声道
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * bytesPerSample, true) // 字节率
  view.setUint16(32, bytesPerSample, true) // 块对齐
  view.setUint16(34, 16, true) // 位深
  writeString(36, 'data')
  view.setUint32(40, samples.length * bytesPerSample, true)
  let offset = 44
  for (let i = 0; i < samples.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += bytesPerSample
  }
  return new Blob([view], { type: 'audio/wav' })
}

// 组件函数命名为 RecordPage 而非 Record：
// 函数声明会同时占据模块的类型空间，遮蔽全局 Record<K,V> 工具类型，
// 导致下方 groupedTags 的 Record<PresetTagCategory, string[]> 标注报 ts2315。
export default function RecordPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [searchParams] = useSearchParams()

  // 入口来源：决定埋点 source、record_submit.has_voice 与描述步骤的引导问题展示
  const entry = parseEntry(searchParams.get('entry'))
  // 编辑模式：?edit=<dreamId> 时预填已有梦境，提交走 PATCH 而非 POST
  const editId = searchParams.get('edit')
  const isEdit = !!editId

  // ---- 向导状态 ----
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [emotion, setEmotion] = useState<Emotion | null>(null)
  const [intensity, setIntensity] = useState(3)
  // 情绪是否展开：默认只展示前 EMOTION_PREVIEW_COUNT 个高频情绪
  const [emotionsExpanded, setEmotionsExpanded] = useState(false)
  const [selectedTags, setSelectedTags] = useState<string[]>([])
  // 已展开的分类（默认折叠，每类仅显示前 CATEGORY_PREVIEW_COUNT 个）
  const [expandedCategories, setExpandedCategories] = useState<PresetTagCategory[]>([])
  // 自定义关键词输入与校验提示
  const [customTag, setCustomTag] = useState('')
  const [customTagError, setCustomTagError] = useState('')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [shareToCommunity, setShareToCommunity] = useState(true)
  const [submitError, setSubmitError] = useState('')

  // ---- 片段记忆（只记得零散片段时，按短文本 + 关键词结构化记录）----
  // 已添加的片段（提交时按顺序映射为 DreamFragmentInput，position 由后端按数组下标生成）
  const [fragments, setFragments] = useState<FragmentDraft[]>([])
  // 正在编辑的片段草稿：文本、关键词输入与已加关键词
  const [fragmentText, setFragmentText] = useState('')
  const [fragmentKeywordInput, setFragmentKeywordInput] = useState('')
  const [fragmentKeywords, setFragmentKeywords] = useState<string[]>([])
  const [fragmentError, setFragmentError] = useState('')

  // ---- 保存结果状态（里程碑 5 安全链路）----
  // 非 null 表示本次保存需停留本页展示安全提示（危机转介卡片 / PII 强制私有）
  const [savedDream, setSavedDream] = useState<Dream | null>(null)
  // 请求 visibility=community 但响应被改写为 private（PII 过滤）时展示提示
  const [showPiiNotice, setShowPiiNotice] = useState(false)
  // 危机转介确认状态：ack 成功后置 true，按钮变为已确认禁用态
  const [acknowledged, setAcknowledged] = useState(false)

  // ---- 语音录制状态 ----
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus>('idle')
  const [recordSeconds, setRecordSeconds] = useState(0)
  const [voiceError, setVoiceError] = useState('')

  // ---- 语音相关 refs（stream / AudioContext / 节点 / PCM 分片 / 计时器 / 计时秒数）----
  const streamRef = useRef<MediaStream | null>(null)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const processorRef = useRef<ScriptProcessorNode | null>(null)
  const pcmChunksRef = useRef<Float32Array[]>([])
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const elapsedRef = useRef(0)
  // 本次会话是否真正使用过语音转写（决定 record_submit.has_voice，与 ?entry= 无关）
  const voiceUsedRef = useRef(false)
  // 进入页面的时间戳，用于 record_submit.duration_ms
  const enteredAtRef = useRef(Date.now())
  // StrictMode 下 effect 双调时防止 record_start 重复上报
  const startTrackedRef = useRef(false)

  // ---- 编辑模式（?edit=<dreamId>）：拉取待编辑梦境并按字段预填向导 ----
  const [prefilled, setPrefilled] = useState(false)
  const editDreamQuery = useQuery({
    queryKey: ['dream', editId],
    queryFn: () => getDream(editId!),
    enabled: isEdit,
    retry: false,
  })
  // 预填只执行一次：数据到达后写入各字段并置 prefilled，避免后续渲染覆盖用户修改
  useEffect(() => {
    const dream = editDreamQuery.data
    if (!dream || prefilled) return
    setEmotion(dream.emotion_primary as Emotion)
    setIntensity(dream.emotion_intensity)
    setSelectedTags(dream.tags)
    setTitle(dream.title ?? '')
    setContent(dream.content)
    setFragments(dream.fragments.map((frag) => ({ text: frag.text, keywords: frag.keywords })))
    setShareToCommunity(dream.visibility === 'community')
    setPrefilled(true)
  }, [editDreamQuery.data, prefilled])
  // 编辑模式加载态：尚未取到并预填时展示占位，避免在空表单上误编辑
  const editLoading = isEdit && !prefilled && !editDreamQuery.isError

  // 进入页面埋点（ref 守卫：只上报一次；编辑模式不视为「开始记录」）
  useEffect(() => {
    if (startTrackedRef.current || isEdit) return
    startTrackedRef.current = true
    track('record_start', { entry })
  }, [entry, isEdit])

  // 进入即校验会话：token 已过期/临期（<1 分钟）时立即单飞刷新续期。
  // 这样用户不必等填完整份记录才在保存时撞 401；refresh token 失效时
  // doRefresh 会清会话并跳登录页——趁表单还是空的，越早发现损失越小。
  // 长时间填写导致 token 中途过期的情况由 API 层 401→刷新→重放兜底。
  useEffect(() => {
    void ensureFreshSession()
  }, [])

  // 浏览器兼容性：缺少 Web Audio / getUserMedia 时隐藏录音入口并提示
  const voiceSupported = !!AudioContextCtor && !!navigator.mediaDevices?.getUserMedia

  /** 释放语音资源：清计时器 + 断开音频节点 + 关闭 AudioContext + 停音轨
   *  （回调参数名 streamTrack 避免遮蔽 track 导入） */
  const releaseVoiceResources = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
    const processor = processorRef.current
    if (processor) {
      processor.onaudioprocess = null
      processor.disconnect()
      processorRef.current = null
    }
    sourceNodeRef.current?.disconnect()
    sourceNodeRef.current = null
    streamRef.current?.getTracks().forEach((streamTrack) => streamTrack.stop())
    streamRef.current = null
    const audioCtx = audioCtxRef.current
    if (audioCtx && audioCtx.state !== 'closed') void audioCtx.close()
    audioCtxRef.current = null
    pcmChunksRef.current = []
    elapsedRef.current = 0
  }, [])

  /** 停止录音：合并 PCM → 编码 WAV → 提交转写（结果追加进正文） */
  const stopRecording = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
    const audioCtx = audioCtxRef.current
    if (!audioCtx) return // 未在录音，忽略重复调用
    // 先取分片与采样率，再释放资源（releaseVoiceResources 会清空分片）
    const chunks = pcmChunksRef.current
    const sampleRate = audioCtx.sampleRate
    const elapsed = elapsedRef.current
    setVoiceStatus('transcribing')
    releaseVoiceResources()

    const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
    if (totalLength === 0) {
      setVoiceStatus('idle')
      setVoiceError(t('record.voice.failed'))
      return
    }
    const merged = new Float32Array(totalLength)
    let offset = 0
    for (const chunk of chunks) {
      merged.set(chunk, offset)
      offset += chunk.length
    }
    // 转写时长夹取到 1-300 秒（服务端契约：duration_sec 1-300）
    const durationSec = Math.min(MAX_RECORD_SECONDS, Math.max(1, Math.round(elapsed)))
    transcribeAudio(encodeWav(merged, sampleRate), durationSec)
      .then((result) => {
        voiceUsedRef.current = true
        // 转写结果追加到正文（保留已手输内容），之后仍可手动编辑
        setContent((prev) =>
          prev.trim() ? `${prev.trimEnd()}\n${result.transcript}` : result.transcript,
        )
        setVoiceStatus('idle')
      })
      .catch(() => {
        setVoiceStatus('idle')
        setVoiceError(t('record.voice.transcribeFailed'))
      })
  }, [releaseVoiceResources, t])

  /** 开始录音：申请麦克风 → 采集 16k 单声道 PCM → 计时（5 分钟自动停止） */
  const startRecording = useCallback(
    async () => {
      if (!voiceSupported || !AudioContextCtor) return
      // 重录前先清理上一次残留的 stream / timer
      releaseVoiceResources()
      setVoiceError('')
      setRecordSeconds(0)

      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        streamRef.current = stream

        // 优先 16k 采样；浏览器不支持指定时回退默认采样率（WAV 头按实际采样率编码，仍自洽）
        const audioCtx = new AudioContextCtor({ sampleRate: RECORD_SAMPLE_RATE })
        audioCtxRef.current = audioCtx
        if (audioCtx.state === 'suspended') await audioCtx.resume()

        const source = audioCtx.createMediaStreamSource(stream)
        sourceNodeRef.current = source
        const processor = audioCtx.createScriptProcessor(4096, 1, 1)
        processorRef.current = processor
        pcmChunksRef.current = []
        processor.onaudioprocess = (event: AudioProcessingEvent) => {
          pcmChunksRef.current.push(new Float32Array(event.inputBuffer.getChannelData(0)))
        }
        // 经 0 增益节点接往 destination：保证 onaudioprocess 触发且不外放造成回声
        const muteGain = audioCtx.createGain()
        muteGain.gain.value = 0
        source.connect(processor)
        processor.connect(muteGain)
        muteGain.connect(audioCtx.destination)

        elapsedRef.current = 0
        setVoiceStatus('recording')
        timerRef.current = setInterval(() => {
          elapsedRef.current += 1
          setRecordSeconds(elapsedRef.current)
          if (elapsedRef.current >= MAX_RECORD_SECONDS) {
            // 到达 5 分钟上限自动停止
            stopRecording()
          }
        }, 1000)
      } catch (error) {
        // 失败时释放已申请的资源，并按错误类型给出提示
        releaseVoiceResources()
        setVoiceStatus('idle')
        const name = error instanceof DOMException ? error.name : ''
        setVoiceError(
          name === 'NotAllowedError' || name === 'SecurityError'
            ? t('record.voice.permissionDenied')
            : t('record.voice.failed'),
        )
      }
    },
    [releaseVoiceResources, stopRecording, t, voiceSupported],
  )

  // 组件卸载：释放计时器、音频节点与麦克风（不触发转写 setState）
  useEffect(() => {
    return () => releaseVoiceResources()
  }, [releaseVoiceResources])

  // 预设标签云（GET /tags/preset，无需登录）
  const presetQuery = useQuery({ queryKey: ['tags', 'preset'], queryFn: getPresetTags })

  // 我的常用关键词（GET /tags/mine，需登录）：含自定义词，按使用频次排序
  const myTagsQuery = useQuery({ queryKey: ['tags', 'mine'], queryFn: getMyTags })

  // 我的常用情绪（GET /emotions/mine，需登录）：按个人使用频次排序
  const myEmotionsQuery = useQuery({ queryKey: ['emotions', 'mine'], queryFn: getMyEmotions })

  /** 第 1 步情绪顺序：先按本人常用（后端频次序），未用过的按 EMOTIONS 兜底顺序补齐 */
  const orderedEmotions = useMemo<Emotion[]>(() => {
    const known = new Set<string>(EMOTIONS)
    const used = (myEmotionsQuery.data?.emotions ?? []).filter(
      (item): item is Emotion => known.has(item),
    )
    const usedSet = new Set<string>(used)
    return [...used, ...EMOTIONS.filter((item) => !usedSet.has(item))]
  }, [myEmotionsQuery.data])

  // 按 category 分组（未知 category 运行时忽略）
  const groupedTags = useMemo(() => {
    const groups: Record<PresetTagCategory, string[]> = {
      scenario: [],
      entity: [],
      setting: [],
    }
    for (const tag of presetQuery.data?.tags ?? []) {
      if (tag.category in groups) {
        groups[tag.category].push(tag.name)
      }
    }
    return groups
  }, [presetQuery.data])

  /** 标签数据为空（分组全空）时展示空态提示 */
  const noPresetTags =
    presetQuery.data !== undefined &&
    Object.values(groupedTags).every((names) => names.length === 0)

  /** 是否走 AI 生成：进入第 3 步且已选关键词（只选情绪用通用问题，无需请求/等待）。 */
  const usesAiQuestions = step === 3 && !!emotion && selectedTags.length > 0

  /**
   * AI 引导问题（第 3 步）：依据所选情绪 + 关键词经后端 AI 综合分析生成。
   * 仅在进入第 3 步且已选关键词时请求；请求进行中展示加载态（避免先闪通用问题）；
   * 只选情绪 / 请求失败 / 返回为空时回退通用问题（who/where/details/feelings）。
   */
  const guidedQuestionsQuery = useQuery({
    queryKey: ['questions', 'guided', emotion, intensity, selectedTags, i18n.language],
    queryFn: () =>
      getGuidedQuestions({
        emotion_primary: emotion!,
        emotion_intensity: intensity,
        keywords: selectedTags,
      }),
    enabled: usesAiQuestions,
    retry: false,
    staleTime: 5 * 60 * 1000,
  })

  /** AI 请求进行中且尚无结果：展示加载态，不提前渲染通用问题。 */
  const guidedQuestionsLoading = usesAiQuestions && guidedQuestionsQuery.isPending

  /** 展示用引导问题：优先用 AI 结果，否则回退通用问题（who/where/details/feelings）。 */
  const guidedQuestions = useMemo(() => {
    const aiQuestions = guidedQuestionsQuery.data?.questions ?? []
    const source =
      aiQuestions.length > 0
        ? aiQuestions
        : (['who', 'where', 'details', 'feelings'] as const).map((key) =>
            t(`record.describeStep.guidedQuestions.${key}`),
          )
    return source.slice(0, MAX_GUIDED_QUESTIONS)
  }, [guidedQuestionsQuery.data, t])

  /** 选中/取消关键词；达到上限后忽略新增 */
  const toggleTag = (name: string) => {
    setSelectedTags((prev) => {
      if (prev.includes(name)) return prev.filter((tag) => tag !== name)
      if (prev.length >= MAX_TAGS) return prev
      return [...prev, name]
    })
  }

  /** 展开/收起某个关键词分类 */
  const toggleCategory = (category: PresetTagCategory) => {
    setExpandedCategories((prev) =>
      prev.includes(category) ? prev.filter((item) => item !== category) : [...prev, category],
    )
  }

  /** 添加自定义关键词：与后端 normalize_tag_names 口径一致（去空白 + 小写 + ≤40 字符）。 */
  const addCustomTag = () => {
    const name = customTag.trim().toLowerCase()
    if (!name) return
    if (name.length > 40) {
      setCustomTagError(t('record.keywordStep.customTooLong'))
      return
    }
    if (selectedTags.includes(name)) {
      setCustomTagError(t('record.keywordStep.customDuplicate'))
      return
    }
    if (selectedTags.length >= MAX_TAGS) {
      setCustomTagError(t('record.keywordStep.limitReached'))
      return
    }
    setSelectedTags((prev) => [...prev, name])
    setCustomTag('')
    setCustomTagError('')
  }

  /** 添加片段关键词：口径与自定义关键词一致（去空白 + 小写 + ≤40 字符 + 去重 + 上限 5）。 */
  const addFragmentKeyword = () => {
    const name = fragmentKeywordInput.trim().toLowerCase()
    if (!name) return
    if (name.length > 40) {
      setFragmentError(t('record.keywordStep.customTooLong'))
      return
    }
    if (fragmentKeywords.includes(name)) {
      setFragmentError(t('record.keywordStep.customDuplicate'))
      return
    }
    if (fragmentKeywords.length >= MAX_FRAGMENT_KEYWORDS) {
      setFragmentError(t('record.describeStep.fragments.keywordLimit'))
      return
    }
    setFragmentKeywords((prev) => [...prev, name])
    setFragmentKeywordInput('')
    setFragmentError('')
  }

  /** 移除某个片段关键词 */
  const removeFragmentKeyword = (name: string) => {
    setFragmentKeywords((prev) => prev.filter((item) => item !== name))
  }

  /** 添加片段：文本必填、数量不超过上限；成功后清空草稿 */
  const addFragment = () => {
    const text = fragmentText.trim()
    if (!text) return
    if (fragments.length >= MAX_FRAGMENTS) {
      setFragmentError(t('record.describeStep.fragments.limitReached'))
      return
    }
    setFragments((prev) => [...prev, { text, keywords: fragmentKeywords }])
    setFragmentText('')
    setFragmentKeywords([])
    setFragmentKeywordInput('')
    setFragmentError('')
  }

  /** 删除已添加的片段（按列表下标） */
  const removeFragment = (index: number) => {
    setFragments((prev) => prev.filter((_, i) => i !== index))
    setFragmentError('')
  }

  // 提交：新建走 POST /dreams（埋点 record_submit 后按需展示安全面板）；
  // 编辑走 PATCH /dreams/{id}（不重复埋点，服务端记 dream_edit），失效缓存后回仪表盘。
  const submitMutation = useMutation({
    mutationFn: (payload: DreamInput) => {
      if (!isEdit) return createDream(payload)
      // 编辑：显式构造 DreamUpdateInput —— 不发送 source / occurred_at（保持后端原值）；
      // tags / fragments 为全量替换，fragments 必须显式传（含空数组）才能清空已有片段。
      const update: DreamUpdateInput = {
        title: payload.title,
        content: payload.content,
        tags: payload.tags,
        emotion_primary: payload.emotion_primary,
        emotion_intensity: payload.emotion_intensity,
        visibility: payload.visibility,
        fragments: payload.fragments ?? [],
      }
      return updateDream(editId!, update)
    },
    onSuccess: (dream, variables) => {
      if (isEdit) {
        // 编辑模式：失效列表 / 热力图 / 本条详情缓存后回仪表盘
        void queryClient.invalidateQueries({ queryKey: ['dreams'] })
        void queryClient.invalidateQueries({ queryKey: ['emotion-heatmap'] })
        void queryClient.invalidateQueries({ queryKey: ['heatmap-day'] })
        void queryClient.invalidateQueries({ queryKey: ['dream', editId] })
        navigate('/app')
        return
      }
      track('record_submit', {
        dream_id: dream.id,
        emotion_primary: variables.emotion_primary,
        emotion_intensity: variables.emotion_intensity,
        has_voice: voiceUsedRef.current,
        source: variables.source,
        duration_ms: Date.now() - enteredAtRef.current,
      })
      void queryClient.invalidateQueries({ queryKey: ['dreams'] })
      // 里程碑 5 安全链路：高风险梦境需展示危机转介卡片；请求 community 却被
      // 强制改为 private（PII 过滤）时需展示提示 —— 两种情况停留本页展示保存
      // 结果面板，其余情况维持原有行为直接回仪表盘。
      const piiForcedPrivate =
        variables.visibility === 'community' &&
        dream.visibility === 'private' &&
        !dream.is_high_risk
      if (dream.is_high_risk || piiForcedPrivate) {
        setShowPiiNotice(piiForcedPrivate)
        setAcknowledged(false)
        setSavedDream(dream)
        // 回到页面顶部，确保保存结果面板（含危机卡片）进入视口
        window.scrollTo({ top: 0, behavior: 'smooth' })
        return
      }
      navigate('/app')
    },
    onError: (error: unknown) => {
      // 422 record_too_short → 语义化提示；其余字符串 detail 直接展示；兜底通用文案
      if (error instanceof ApiError && error.status === 422 && error.detail === 'record_too_short') {
        setSubmitError(t('record.errors.recordTooShort'))
        return
      }
      if (error instanceof ApiError && typeof error.detail === 'string' && error.detail) {
        setSubmitError(error.detail)
        return
      }
      setSubmitError(t('record.errors.generic'))
    },
  })

  // 危机转介资源（里程碑 5）：仅保存结果为高风险时拉取，country 按 UI 语言推导
  // （referralCountry()）；失败静默降级（retry: false，不弹错误），卡片退化为静态关怀文案 + 通用求助提示。
  const referralsQuery = useQuery({
    queryKey: ['safety', 'referrals', savedDream?.id, referralCountry()],
    queryFn: () => getSafetyReferrals(savedDream!.id, referralCountry()),
    enabled: savedDream?.is_high_risk === true,
    retry: false,
  })

  // 确认危机转介（POST /safety/events/{event_id}/ack）：成功后按钮置为已确认
  // 禁用态；失败时按钮保持可点以便重试，卡片内不展示错误信息（静默处理）。
  const ackMutation = useMutation({
    mutationFn: ackSafetyEvent,
    onSuccess: () => setAcknowledged(true),
  })

  /** 提交校验：正文、关键词、片段至少其一非空 */
  const canSubmit =
    content.trim().length > 0 || selectedTags.length > 0 || fragments.length > 0

  const handleSubmit = () => {
    if (!emotion || submitMutation.isPending) return
    setSubmitError('')
    // 片段按添加顺序映射（position 由后端按数组下标生成）
    const fragmentPayload: DreamFragmentInput[] = fragments.map((frag) => ({
      text: frag.text,
      keywords: frag.keywords,
    }))
    const payload: DreamInput = {
      title: title.trim() ? title.trim() : null,
      content,
      tags: selectedTags,
      emotion_primary: emotion,
      emotion_intensity: intensity,
      // occurred_at 默认不传（由后端取当前时间）
      source: entry,
      visibility: shareToCommunity ? 'community' : 'private',
      ...(fragmentPayload.length > 0 ? { fragments: fragmentPayload } : {}),
    }
    submitMutation.mutate(payload)
  }

  /** 步骤指示器：当前步高亮；已完成的步可点击回退；未到达的步禁用 */
  const renderStepIndicator = () => (
    <div className="flex flex-wrap items-center gap-2 mb-8">
      {STEPS.map((item, idx) => (
        <Fragment key={item.index}>
          {idx > 0 && <span className="h-px w-4 sm:w-6 bg-primary-100" aria-hidden="true" />}
          <button
            type="button"
            disabled={item.index >= step}
            onClick={() => setStep(item.index)}
            className={
              item.index === step
                ? 'rounded-full bg-primary-500 px-3 py-2 sm:px-4 sm:py-1.5 text-sm font-medium text-white'
                : item.index < step
                  ? 'rounded-full bg-primary-50 px-3 py-2 sm:px-4 sm:py-1.5 text-sm font-medium text-primary-700 hover:bg-primary-100'
                  : 'rounded-full bg-surface-dark px-3 py-2 sm:px-4 sm:py-1.5 text-sm font-medium text-ink-light'
            }
          >
            {t(item.key)}
          </button>
        </Fragment>
      ))}
    </div>
  )

  /** 第 1 步：情绪单选（默认展示前 8 个，本人常用优先，「更多」展开全部 24 种）+ 强度 1-5 */
  const renderEmotionStep = () => {
    const hasMoreEmotions = orderedEmotions.length > EMOTION_PREVIEW_COUNT
    const visibleEmotions = emotionsExpanded ? orderedEmotions : orderedEmotions.slice(0, EMOTION_PREVIEW_COUNT)
    return (
      <section>
        <h2 className="text-lg font-semibold text-ink mb-1">{t('record.emotionStep.title')}</h2>
        <p className="text-ink-light mb-6">{t('record.emotionStep.subtitle')}</p>

        <div className="mb-8">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {visibleEmotions.map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setEmotion(item)}
                aria-pressed={emotion === item}
                className={emotion === item ? 'btn btn-primary' : 'btn btn-secondary'}
              >
                {t(`record.emotions.${item}`)}
              </button>
            ))}
          </div>
          {hasMoreEmotions && (
            <div className="mt-3">
              <button
                type="button"
                onClick={() => setEmotionsExpanded((prev) => !prev)}
                aria-expanded={emotionsExpanded}
                className="self-center px-1 text-sm font-medium text-primary-500 hover:text-primary-700 hover:underline"
              >
                {emotionsExpanded ? t('record.emotionStep.showLess') : t('record.emotionStep.showMore')}
                <span aria-hidden="true" className="ml-1">
                  {emotionsExpanded ? '▴' : '▾'}
                </span>
              </button>
            </div>
          )}
        </div>

        <p className="form-label mb-2">{t('record.emotionStep.intensityLabel')}</p>
        <div className="flex items-center gap-2">
          {[1, 2, 3, 4, 5].map((value) => (
            <button
              key={value}
              type="button"
              onClick={() => setIntensity(value)}
              aria-pressed={intensity >= value}
              aria-label={String(value)}
              className={
                value <= intensity
                  ? 'h-11 w-11 rounded-full bg-primary-500 text-sm font-medium text-white'
                  : 'h-11 w-11 rounded-full bg-primary-50 text-sm font-medium text-primary-700 hover:bg-primary-100'
              }
            >
              {value}
            </button>
          ))}
        </div>
        <p className="text-sm text-ink-light mt-2">{t('record.emotionStep.intensityHint')}</p>
      </section>
    )
  }

  /** 第 2 步：预设标签云（按分类分组，每类默认 5 个可展开，最多选 5 个，可移除） */
  const renderKeywordStep = () => {
    const atLimit = selectedTags.length >= MAX_TAGS
    return (
      <section>
        <h2 className="text-lg font-semibold text-ink mb-1">{t('record.keywordStep.title')}</h2>
        <p className="text-ink-light mb-4">{t('record.keywordStep.subtitle')}</p>

        {/* 已选关键词（点击移除） */}
        {selectedTags.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 mb-4">
            <span className="text-sm text-ink-light">
              {t('record.keywordStep.selectedCount', { current: selectedTags.length })}
            </span>
            {selectedTags.map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => toggleTag(name)}
                title={t('record.keywordStep.remove')}
                className="flex items-center gap-1 rounded-full bg-primary-500 px-3 py-1 text-sm text-white"
              >
                {t(`tags.preset.${name}`, { defaultValue: name })}
                <span aria-hidden="true">×</span>
              </button>
            ))}
          </div>
        )}
        {atLimit && <p className="text-sm text-warning-dark mb-4">{t('record.keywordStep.limitReached')}</p>}

        {/* 我的常用关键词（含自定义词，按使用频次排序） */}
        {myTagsQuery.data !== undefined && myTagsQuery.data.tags.length > 0 && (
          <div className="mb-4">
            <p className="form-label mb-2">{t('record.keywordStep.myTagsLabel')}</p>
            <div className="flex flex-wrap gap-2">
              {myTagsQuery.data.tags.map((name) => (
                <button
                  key={name}
                  type="button"
                  onClick={() => toggleTag(name)}
                  aria-pressed={selectedTags.includes(name)}
                  className={selectedTags.includes(name) ? 'btn btn-primary' : 'btn btn-secondary'}
                >
                  {t(`tags.preset.${name}`, { defaultValue: name })}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* 自定义关键词输入（预置词表里没有时可自行添加） */}
        <div className="mb-5">
          <p className="form-label mb-2">{t('record.keywordStep.customLabel')}</p>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={customTag}
              maxLength={40}
              disabled={atLimit}
              onChange={(e) => {
                setCustomTag(e.target.value)
                setCustomTagError('')
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  addCustomTag()
                }
              }}
              placeholder={t('record.keywordStep.customPlaceholder')}
              className="input-field"
            />
            <button
              type="button"
              onClick={addCustomTag}
              disabled={atLimit || !customTag.trim()}
              className="btn btn-secondary shrink-0"
            >
              {t('record.keywordStep.customAdd')}
            </button>
          </div>
          {customTagError && (
            <p className="mt-2 text-sm text-error-dark" role="alert">
              {customTagError}
            </p>
          )}
        </div>

        {presetQuery.isPending && <p className="text-ink-light">{t('record.keywordStep.loading')}</p>}
        {presetQuery.isError && <p className="text-ink-light">{t('record.keywordStep.empty')}</p>}
        {noPresetTags && <p className="text-ink-light">{t('record.keywordStep.empty')}</p>}

        {presetQuery.data && !noPresetTags && (
          <div className="space-y-5">
            {(Object.keys(groupedTags) as PresetTagCategory[]).map((category) => {
              const names = groupedTags[category]
              if (names.length === 0) return null
              const expanded = expandedCategories.includes(category)
              const visibleNames = expanded ? names : names.slice(0, CATEGORY_PREVIEW_COUNT)
              const hasMore = names.length > CATEGORY_PREVIEW_COUNT
              return (
                <div key={category}>
                  <p className="form-label mb-2">{t(`record.keywordStep.categories.${category}`)}</p>
                  <div className="flex flex-wrap gap-2">
                    {visibleNames.map((name) => (
                      <button
                        key={name}
                        type="button"
                        onClick={() => toggleTag(name)}
                        aria-pressed={selectedTags.includes(name)}
                        className={selectedTags.includes(name) ? 'btn btn-primary' : 'btn btn-secondary'}
                      >
                        {t(`tags.preset.${name}`, { defaultValue: name })}
                      </button>
                    ))}
                    {hasMore && (
                      <button
                        type="button"
                        onClick={() => toggleCategory(category)}
                        className="self-center px-1 text-sm font-medium text-primary-500 hover:text-primary-700 hover:underline"
                      >
                        {expanded ? t('record.keywordStep.showLess') : t('record.keywordStep.showMore')}
                        <span aria-hidden="true" className="ml-1">
                          {expanded ? '▴' : '▾'}
                        </span>
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>
    )
  }

  /** 第 3 步：标题（可选）+ 语音录制 + 引导问题 + 正文 + 分享开关 */
  const renderDescribeStep = () => (
    <section>
      <h2 className="text-lg font-semibold text-ink mb-6">{t('record.describeStep.title')}</h2>

      {/* 标题（可选，≤120 字符） */}
      <div className="mb-5">
        <label htmlFor="dream-title" className="form-label mb-1 block">
          {t('record.describeStep.titleLabel')}
        </label>
        <input
          id="dream-title"
          type="text"
          value={title}
          maxLength={120}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={t('record.describeStep.titlePlaceholder')}
          className="input-field"
        />
      </div>

      {/* 语音录制区 */}
      <div className="mb-5">
        <p className="form-label mb-2">{t('record.voice.label')}</p>
        {voiceSupported ? (
          <div className="rounded-lg border border-primary-100 bg-primary-50 p-4">
            <div className="flex items-center gap-3">
              {voiceStatus === 'idle' && (
                <button type="button" onClick={() => void startRecording()} className="btn btn-secondary">
                  {t('record.voice.record')}
                </button>
              )}
              {voiceStatus === 'recording' && (
                <>
                  <span className="h-3 w-3 rounded-full bg-error animate-pulse" aria-hidden="true" />
                  <span className="text-sm font-medium text-ink">
                    {t('record.voice.recording', { time: formatRecordTime(recordSeconds) })}
                  </span>
                  <button type="button" onClick={stopRecording} className="btn btn-secondary ml-auto">
                    {t('record.voice.stop')}
                  </button>
                </>
              )}
              {voiceStatus === 'transcribing' && (
                <span className="text-sm text-ink-light">{t('record.voice.transcribing')}</span>
              )}
            </div>
            {voiceError && (
              <p className="mt-2 text-sm text-error-dark" role="alert">
                {voiceError}
              </p>
            )}
            <p className="mt-2 text-xs text-ink-light">{t('record.voice.autoStopNote')}</p>
          </div>
        ) : (
          <p className="text-sm text-ink-light">{t('record.voice.unsupported')}</p>
        )}
      </div>

      {/* 引导问题：AI 生成中展示加载态，其余按所选项展示 AI / 通用问题 */}
      <div className="mb-5 rounded-lg border border-primary-100 bg-primary-50 p-4">
        <p className="form-label mb-2">{t('record.describeStep.guidedQuestionsTitle')}</p>
        {guidedQuestionsLoading ? (
          <p className="text-sm text-ink-light">{t('record.describeStep.guidedQuestionsLoading')}</p>
        ) : (
          <ul className="list-disc pl-5 text-sm text-ink space-y-1">
            {guidedQuestions.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        )}
      </div>

      {/* 片段记忆（可选）：只记得零散细节时，按「短文本 + 关键词」逐条记录 */}
      <div className="mb-5">
        <p className="form-label mb-1">{t('record.describeStep.fragments.title')}</p>
        <p className="text-sm text-ink-light mb-3">{t('record.describeStep.fragments.subtitle')}</p>

        {/* 已添加的片段列表 */}
        {fragments.length > 0 && (
          <ul className="mb-3 space-y-2">
            {fragments.map((frag, index) => (
              <li
                key={index}
                className="flex items-start gap-3 rounded-lg border border-primary-100 bg-primary-50 p-3"
              >
                <div className="min-w-0 flex-1">
                  <p className="break-words text-sm text-ink whitespace-pre-line">{frag.text}</p>
                  {frag.keywords.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {frag.keywords.map((name) => (
                        <span
                          key={name}
                          className="rounded-full bg-white px-2 py-0.5 text-xs text-primary-700"
                        >
                          {t(`tags.preset.${name}`, { defaultValue: name })}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => removeFragment(index)}
                  className="shrink-0 text-sm text-error-dark hover:underline"
                >
                  {t('record.describeStep.fragments.remove')}
                </button>
              </li>
            ))}
          </ul>
        )}

        {/* 新增片段表单 */}
        <div className="space-y-3 rounded-lg border border-primary-100 p-3">
          <textarea
            value={fragmentText}
            maxLength={FRAGMENT_MAX_CHARS}
            onChange={(e) => setFragmentText(e.target.value)}
            placeholder={t('record.describeStep.fragments.textPlaceholder')}
            className="input-field min-h-[80px]"
          />

          <div>
            <p className="form-label mb-1">{t('record.describeStep.fragments.keywordLabel')}</p>
            {fragmentKeywords.length > 0 && (
              <div className="mb-2 flex flex-wrap gap-2">
                {fragmentKeywords.map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => removeFragmentKeyword(name)}
                    title={t('record.keywordStep.remove')}
                    className="flex items-center gap-1 rounded-full bg-primary-500 px-3 py-1 text-sm text-white"
                  >
                    {t(`tags.preset.${name}`, { defaultValue: name })}
                    <span aria-hidden="true">×</span>
                  </button>
                ))}
              </div>
            )}
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={fragmentKeywordInput}
                maxLength={40}
                disabled={fragmentKeywords.length >= MAX_FRAGMENT_KEYWORDS}
                onChange={(e) => {
                  setFragmentKeywordInput(e.target.value)
                  setFragmentError('')
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    addFragmentKeyword()
                  }
                }}
                placeholder={t('record.describeStep.fragments.keywordPlaceholder')}
                className="input-field"
              />
              <button
                type="button"
                onClick={addFragmentKeyword}
                disabled={
                  fragmentKeywords.length >= MAX_FRAGMENT_KEYWORDS || !fragmentKeywordInput.trim()
                }
                className="btn btn-secondary shrink-0"
              >
                {t('record.describeStep.fragments.keywordAdd')}
              </button>
            </div>
          </div>

          {fragmentError && (
            <p className="text-sm text-error-dark" role="alert">
              {fragmentError}
            </p>
          )}

          <button
            type="button"
            onClick={addFragment}
            disabled={!fragmentText.trim() || fragments.length >= MAX_FRAGMENTS}
            className="btn btn-secondary"
          >
            {t('record.describeStep.fragments.add')}
          </button>
          {fragments.length >= MAX_FRAGMENTS && (
            <p className="text-sm text-warning-dark">{t('record.describeStep.fragments.limitReached')}</p>
          )}
        </div>
      </div>

      {/* 正文（≤20000 字符） */}
      <div className="mb-5">
        <label htmlFor="dream-content" className="form-label mb-1 block">
          {t('record.describeStep.contentLabel')}
        </label>
        <textarea
          id="dream-content"
          value={content}
          maxLength={20000}
          onChange={(e) => setContent(e.target.value)}
          placeholder={t('record.describeStep.contentPlaceholder')}
          className="input-field min-h-[200px]"
        />
      </div>

      {/* 匿名分享开关（默认开） */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          role="switch"
          aria-checked={shareToCommunity}
          onClick={() => setShareToCommunity((prev) => !prev)}
          className={
            shareToCommunity
              ? "relative h-6 w-11 rounded-full bg-primary-500 transition-colors before:absolute before:-inset-3 before:content-['']"
              : "relative h-6 w-11 rounded-full bg-surface-dark transition-colors before:absolute before:-inset-3 before:content-['']"
          }
        >
          <span
            className={
              shareToCommunity
                ? 'absolute left-6 top-0.5 h-5 w-5 rounded-full bg-white transition-all'
                : 'absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white transition-all'
            }
            aria-hidden="true"
          />
        </button>
        <span className="text-sm text-ink">{t('record.visibility.label')}</span>
      </div>
    </section>
  )

  /**
   * 危机转介卡片（里程碑 5）：不可关闭/折叠（无 X 按钮）。
   * 展示 flag_type 对应的关怀文案 + 转介资源外链（target="_blank" rel="noreferrer"）；
   * referrals 加载中或请求失败时静默降级为静态关怀文案 + 通用求助提示。
   */
  const renderCrisisCard = () => {
    const data = referralsQuery.data
    return (
      <section className="rounded border border-error/20 bg-error/5 p-5" aria-live="polite">
        <h3 className="font-semibold text-ink mb-1">{t('record.saved.crisisCard.title')}</h3>
        {/* 关怀文案：拿到 flag_type 后按类型展示；否则退化为静态文案 */}
        <p className="text-sm text-ink mb-3">
          {data
            ? t(`record.saved.crisisCard.care.${data.flag_type}`)
            : t('record.saved.crisisCard.careFallback')}
        </p>

        {data && data.referrals.length > 0 && (
          <ul className="mb-3 space-y-2">
            {data.referrals.map((referral) => (
              <li key={`${referral.name}-${referral.url}`} className="text-sm">
                <a href={referral.url} target="_blank" rel="noreferrer" className="font-medium">
                  {referral.name}
                </a>
                <span className="text-ink-light">
                  {' · '}
                  {referral.contact}
                  {' · '}
                  {referral.region_label}
                </span>
              </li>
            ))}
          </ul>
        )}

        {/* 静默降级：referrals 缺失或为空时展示通用求助提示 */}
        {(!data || data.referrals.length === 0) && (
          <p className="text-sm text-ink-light mb-3">{t('record.saved.crisisCard.emergencyLine')}</p>
        )}

        {/* 确认按钮：ack 成功后置为禁用的已确认态，卡片本身保留；降级态无 event_id 时不展示 */}
        {data && (
          <button
            type="button"
            onClick={() => ackMutation.mutate(data.event_id)}
            disabled={acknowledged || ackMutation.isPending}
            className="btn btn-primary"
          >
            {acknowledged
              ? t('record.saved.crisisCard.acknowledged')
              : t('record.saved.crisisCard.gotIt')}
          </button>
        )}
      </section>
    )
  }

  /** 保存结果面板：PII 强制私有提示 / 危机转介卡片 / 回仪表盘入口（不阻断其他操作） */
  const renderSavedNotice = (dream: Dream) => (
    <div className="space-y-6" role="status">
      <h2 className="text-lg font-semibold text-ink">{t('record.saved.title')}</h2>

      {/* PII 强制私有提示（请求 community 但响应被服务端改写为 private 且非高风险） */}
      {showPiiNotice && (
        <p className="rounded bg-warning/10 px-4 py-3 text-sm text-warning-dark">
          {t('record.saved.piiForcedPrivate')}
        </p>
      )}

      {dream.is_high_risk && renderCrisisCard()}

      <button type="button" onClick={() => navigate('/app')} className="btn btn-primary">
        {t('record.saved.goToDashboard')}
      </button>
    </div>
  )

  return (
    <div className="bg-surface-light py-10 md:py-16">
      <div className="container-page">
        <div className="max-w-2xl mx-auto">
          {/* 保存成功后展示结果面板，向导标题与步骤指示器不再显示；编辑模式预填完成前 / 拉取失败时同样隐藏 */}
          {!savedDream && !editLoading && !editDreamQuery.isError && (
            <>
              <h1 className="text-2xl font-bold text-ink mb-2">
                {isEdit ? t('record.editTitle') : t('record.title')}
              </h1>
              <p className="text-ink-light mb-6">
                {t('record.stepOf', { current: step, total: STEPS.length })}
              </p>

              {renderStepIndicator()}
            </>
          )}

          <div className="card p-4 sm:p-8">
            {savedDream ? (
              renderSavedNotice(savedDream)
            ) : editLoading ? (
              <p className="text-ink-light">{t('record.loading')}</p>
            ) : editDreamQuery.isError ? (
              // 编辑模式拉取失败：提示并给出口（返回仪表盘），避免在空表单上误建新梦境
              <div className="space-y-4" role="alert">
                <p className="rounded bg-error/10 px-4 py-3 text-sm text-error-dark">
                  {t('record.editLoadError')}
                </p>
                <button type="button" onClick={() => navigate('/app')} className="btn btn-secondary">
                  {t('record.saved.goToDashboard')}
                </button>
              </div>
            ) : (
              <>
                {step === 1 && renderEmotionStep()}
                {step === 2 && renderKeywordStep()}
                {step === 3 && renderDescribeStep()}

                {/* 提交错误（422 record_too_short 等后端 detail） */}
                {submitError && (
                  <p className="mt-6 rounded bg-error/10 px-4 py-3 text-sm text-error-dark" role="alert">
                    {submitError}
                  </p>
                )}

                {/* 底部操作按钮 */}
                <div className="mt-8 flex items-center justify-between gap-4">
                  {step > 1 ? (
                    <button
                      type="button"
                      onClick={() => setStep((prev) => (prev === 3 ? 2 : 1))}
                      className="btn btn-secondary"
                    >
                      {t('record.back')}
                    </button>
                  ) : (
                    <span />
                  )}
                  {step < 3 ? (
                    <button
                      type="button"
                      onClick={() => setStep((prev) => (prev === 1 ? 2 : 3))}
                      disabled={step === 1 && !emotion}
                      className="btn btn-primary"
                    >
                      {t('record.next')}
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={handleSubmit}
                      disabled={!emotion || !canSubmit || submitMutation.isPending}
                      className="btn btn-primary"
                    >
                      {submitMutation.isPending
                        ? t(isEdit ? 'record.editSubmitting' : 'record.submitting')
                        : t(isEdit ? 'record.editSubmit' : 'record.submit')}
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
