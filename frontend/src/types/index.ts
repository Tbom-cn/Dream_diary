/**
 * 与后端 API 契约对应的共享类型定义。
 * 字段与 backend/app/schemas/ 下的 Pydantic 模型一一对应。
 */

/** 注册请求的同意项（扁平对象；服务端要求三项全部为 true） */
export interface Consents {
  terms_of_service: boolean
  privacy_policy: boolean
  age_declaration: boolean
}

/** 注册请求体（POST /api/v1/auth/register） */
export interface RegisterPayload {
  email: string
  password: string
  birth_year: number
  country: string
  timezone: string
  consents: Consents
  /** 分享落地页 CTA 转介归因（/register?ref={token}），里程碑 10 起可选 */
  referrer_share_token?: string
}

/** 登录 / 刷新返回的 token 对 */
export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
}

/** 用户状态（backend/app/models/user.py UserStatus） */
export type UserStatus = 'active' | 'pending_verification' | 'banned'

/** 当前用户信息（GET /api/v1/auth/me，id 为 UUID 字符串） */
export interface User {
  id: string
  email: string
  status: UserStatus
  birth_year?: number
  country?: string
  timezone?: string
  created_at?: string
  /** 里程碑 7：社区设置（MeOut 附带；匿名标识由社区设置接口惰性分配） */
  community_default_public?: boolean
  display_name?: string | null
  anonymous_alias?: string | null
}

/** 注册响应（201；auto-verify 模式下附带 token 对，客户端可直接进入应用） */
export interface RegisterResult extends User {
  access_token?: string | null
  refresh_token?: string | null
  token_type?: string | null
}

/** 单条埋点事件（字段名对齐 backend/app/schemas/events.py 的 EventIn） */
export interface TrackEvent {
  event: string
  occurred_at: string
  props?: Record<string, unknown>
  /** 匿名上报的客户端标识（前端生成的 UUID） */
  anonymous_id?: string
}

/** 批量埋点请求体（单批最多 50 条） */
export interface BatchEventsPayload {
  events: TrackEvent[]
}

/*
 * ---------------------------------------------------------------------------
 * 梦境记录（里程碑 4）：/api/v1/dreams、/api/v1/tags、/api/v1/asr
 * ---------------------------------------------------------------------------
 */

/**
 * 情绪枚举（24 种，与服务端 emotion_primary 枚举一致）。
 * 数组顺序 = 兜底展示顺序（本人常用情绪优先，未用过的按本数组补齐，见 Record.tsx）；
 * 前 EMOTION_PREVIEW_COUNT 个默认展示，其余由「更多」展开。
 * 该顺序不影响任何业务逻辑，其他引用处仅做 includes 判断。
 */
export const EMOTIONS = [
  'happy',
  'anxious',
  'confused',
  'sad',
  'fearful',
  'calm',
  'excited',
  'angry',
  'surprised',
  'lonely',
  'loved',
  'grateful',
  'surreal',
  'helpless',
  'curious',
  'proud',
  'guilty',
  'numb',
  'ashamed',
  'disgusted',
  'jealous',
  'awe',
  'detached',
  'determined',
] as const

/** 情绪类型（EMOTIONS 的成员联合） */
export type Emotion = (typeof EMOTIONS)[number]

/** 记录来源（source 按入口决定） */
export type DreamSource = 'manual' | 'voice'

/** 可见性 */
export type DreamVisibility = 'community' | 'private'

/** 梦境片段（FragmentOut；keywords 为该片段自己的关键词，走 Tag 实体） */
export interface DreamFragment {
  id: string
  text: string
  keywords: string[]
  position: number
}

/** 创建/更新片段请求体（FragmentIn；text 1~500 字，keywords 最多 5 个） */
export interface DreamFragmentInput {
  text: string
  keywords?: string[]
}

/** 梦境记录（POST /api/v1/dreams 201 响应 / GET /api/v1/dreams/{id}，即 DreamOut） */
export interface Dream {
  id: string
  title: string | null
  content: string
  summary_blurred: string
  emotion_primary: string
  emotion_intensity: number
  occurred_at: string
  source: string
  visibility: DreamVisibility
  is_high_risk: boolean
  tags: string[]
  fragments: DreamFragment[]
  created_at: string
  updated_at: string
}

/** 创建梦境请求体（POST /api/v1/dreams；content、tags、fragments 不可同时为空，否则 422 record_too_short） */
export interface DreamInput {
  title?: string | null
  content: string
  tags: string[]
  emotion_primary: Emotion
  emotion_intensity: number
  occurred_at?: string
  source: DreamSource
  visibility?: DreamVisibility
  fragments?: DreamFragmentInput[]
}

/** 更新梦境请求体（PATCH /api/v1/dreams/{id}，所有字段均可选；fragments 为全量替换） */
export interface DreamUpdateInput {
  title?: string | null
  content?: string
  tags?: string[]
  emotion_primary?: Emotion
  emotion_intensity?: number
  visibility?: DreamVisibility
  occurred_at?: string
  fragments?: DreamFragmentInput[]
}

/** 梦境分页列表响应（GET /api/v1/dreams，按 created_at 倒序） */
export interface DreamListResponse {
  items: Dream[]
  total: number
  page: number
  page_size: number
}

/** 预设标签分类 */
export type PresetTagCategory = 'scenario' | 'entity' | 'setting'

/** 预设标签（GET /api/v1/tags/preset，无需登录） */
export interface PresetTag {
  name: string
  category: PresetTagCategory
}

/** 预设标签响应体 */
export interface PresetTagListResponse {
  tags: PresetTag[]
}

/** 「我的常用关键词」响应体（GET /api/v1/tags/mine，需登录；含自定义词） */
export interface MyTagsResponse {
  tags: string[]
}

/** 「我的常用情绪」响应体（GET /api/v1/emotions/mine，需登录；按使用频次降序） */
export interface MyEmotionsResponse {
  emotions: string[]
}

/** 关键词推荐响应体（POST /api/v1/tags/suggest，无需登录） */
export interface SuggestTagsResponse {
  tags: string[]
}

/** 语音转写响应体（POST /api/v1/asr/transcribe） */
export interface TranscribeResult {
  transcript: string
  provider: string
}

/** 引导问题请求体（POST /api/v1/questions/guided；关键词至少 1 个、最多 5 个） */
export interface GuidedQuestionsInput {
  emotion_primary: Emotion
  emotion_intensity: number
  keywords: string[]
}

/** 引导问题响应体（AI 生成失败时为空数组，前端回退通用引导问题） */
export interface GuidedQuestionsResponse {
  questions: string[]
}

/*
 * ---------------------------------------------------------------------------
 * 安全链路（里程碑 5）：/api/v1/safety
 * ---------------------------------------------------------------------------
 */

/** 高风险标记类型（GET /api/v1/safety/referrals 的 flag_type 枚举） */
export type SafetyFlagType = 'self_harm' | 'violence' | 'trauma' | 'distress'

/** 单条危机转介资源（名称 / 联系方式 / 外链 / 地区标签） */
export interface ReferralResource {
  name: string
  contact: string
  url: string
  region_label: string
}

/** 危机转介响应体（GET /api/v1/safety/referrals?dream_id=&country=，需 Bearer 头；404 表示梦境非本人或不满足高风险条件） */
export interface SafetyReferralsResponse {
  event_id: string
  flag_type: SafetyFlagType
  referrals: ReferralResource[]
}

/*
 * ---------------------------------------------------------------------------
 * 梦境解读（里程碑 6）：/api/v1/dreams/{id}/analysis、/api/v1/analyses/{id}/feedback
 * ---------------------------------------------------------------------------
 */

/** 解读视角轨道：psychology 心理学 / neuroscience 神经科学 / symbolic 象征命理 / metaphysical 玄学 */
export type AnalysisLensTrack = 'psychology' | 'neuroscience' | 'symbolic' | 'metaphysical'

/** 单条视角（payload.lenses 元素；track/label 由服务端以注册表覆盖） */
export interface AnalysisLens {
  lens_id: string
  track: AnalysisLensTrack
  label: string
  hypothesis: string
  /** 服务端已把 high 钳制为 medium，此处保留枚举以兼容 */
  confidence: 'low' | 'medium' | 'high'
  evidence?: string[]
  sources?: { title: string; note: string }[]
}

/** 解读主题 */
export interface AnalysisTheme {
  name: string
  weight: 'low' | 'medium' | 'high'
  summary: string
}

/** 梦境符号 */
export interface AnalysisSymbol {
  name: string
  personal_meaning: string
  cultural_meaning: string
}

/** 运势提示条目 */
export interface FortuneAspect {
  area: 'emotion' | 'relationship' | 'career' | 'health_lifestyle' | 'wealth'
  hint: string
  timeframe: string
}

/** 运势提示（safety 裁剪后可为 null） */
export interface FortuneHint {
  tone: 'positive' | 'neutral' | 'caution'
  aspects: FortuneAspect[]
}

/** 现实生活关联 */
export interface WakingLifeLink {
  anchor: string
  link: string
}

/** 安全块（服务端覆盖生成，flag!=none 时前端展示危机卡片） */
export interface AnalysisSafetyBlock {
  flag: SafetyFlagType | 'none'
  flag_type: string | null
  handled: boolean
}

/** 解读 payload（status=ready 时非空；schema_version="1.0"） */
export interface AnalysisPayload {
  schema_version: string
  themes: AnalysisTheme[]
  lenses: AnalysisLens[]
  symbols: AnalysisSymbol[]
  fortune_hint: FortuneHint | null
  links_to_waking_life: WakingLifeLink[]
  questions: string[]
  safety: AnalysisSafetyBlock
  disclaimer: string
}

/** 解读响应（AnalysisOut；payload 仅在 status=ready 时非空） */
export interface Analysis {
  id: string
  dream_id: string
  version: number
  is_current: boolean
  status: 'pending' | 'ready' | 'failed'
  schema_version: string
  payload: AnalysisPayload | null
  model_used: string | null
  prompt_version: string
  lens_set: string
  /** 生成时内容语言快照：与当前 UI 语言不一致时提示并可重新生成 */
  language: string
  created_at: string
  /** 内容过时标记：解读落库后正文/片段被编辑过（编辑后重新生成会自动恢复） */
  is_stale: boolean
}

/** 满意度反馈请求体（helpful=false 时可选预设 reason_code） */
export interface AnalysisFeedbackInput {
  helpful: boolean
  reason_code?: string | null
}

/** 满意度反馈响应体（AnalysisFeedbackOut） */
export interface AnalysisFeedbackOut {
  analysis_id: string
  helpful: boolean
  reason_code: string | null
}

/*
 * ---------------------------------------------------------------------------
 * 梦境社区（里程碑 7）：/api/v1/community
 * ---------------------------------------------------------------------------
 */

/** 信息流排序 tab */
export type CommunityFeedTab = 'latest' | 'most_liked' | 'favorites'

/**
 * 社区卡片（CommunityCardOut）：
 * 只展示脱敏摘要与互动计数，不含原文、解读全文与账号信息（文档「三、3」）。
 */
export interface CommunityCard {
  id: string
  title: string | null
  summary_blurred: string
  emotion_primary: string
  emotion_intensity: number
  tags: string[]
  author_alias: string
  created_at: string
  like_count: number
  favorite_count: number
  comment_count: number
  liked_by_me: boolean
  favorited_by_me: boolean
  /** 「有 N 人做过类似的梦」：全站同情绪公开梦境的独立作者数（去掉作者本人） */
  resonance_count: number
}

/** 社区信息流分页响应（CommunityFeedOut） */
export interface CommunityFeedResponse {
  items: CommunityCard[]
  total: number
  page: number
  page_size: number
}

/** 社区评论（CommentOut，仅 normal 状态对外展示） */
export interface CommunityComment {
  id: string
  content: string
  author_alias: string
  created_at: string
}

/** 评论创建响应（CommentCreateOut）：status=pending_review 表示审核命中暂不公开 */
export interface CommunityCommentCreateOut extends CommunityComment {
  status: string
}

/** 卡片详情（CommunityCardDetailOut）：卡片字段 + 完整脱敏正文 + 评论列表（仅 normal） */
export interface CommunityCardDetail extends CommunityCard {
  /** 完整脱敏正文（PII 掩码、不截断，正文为空时回退片段拼接）：详情页完整展示梦境原文 */
  content_blurred: string
  comments: CommunityComment[]
}

/** 点赞/收藏 toggle 响应（like 与 favorite 端点均返回 liked 键，幂等 toggle） */
export interface InteractionToggleResult {
  liked: boolean
  count: number
}

/** 举报原因码（与服务端 REPORT_REASON_CODES allowlist 一致） */
export const REPORT_REASON_CODES = [
  'spam',
  'abuse',
  'sexual_content',
  'violence',
  'privacy',
  'other',
] as const

export type ReportReasonCode = (typeof REPORT_REASON_CODES)[number]

/** 举报请求体（ReportIn）：目标为梦境卡片或评论，二选一 */
export interface CommunityReportInput {
  target_type: 'dream' | 'comment'
  dream_id?: string | null
  comment_id?: string | null
  reason_code: ReportReasonCode
  reason_detail?: string | null
}

/** 举报受理响应（ReportOut）：status=open，处置结果由后台 AI 复审异步写入 */
export interface CommunityReportOut {
  id: string
  status: string
}

/** 社区设置（CommunitySettingsOut） */
export interface CommunitySettings {
  community_default_public: boolean
  display_name: string | null
  anonymous_alias: string
  alias_rotated_at: string | null
}

/** 社区设置更新（CommunitySettingsIn，PATCH 语义全部可选；关闭公开默认会批量下架历史公开卡片） */
export interface CommunitySettingsUpdate {
  community_default_public?: boolean
  display_name?: string | null
}

/*
 * ---------------------------------------------------------------------------
 * 情绪热力图与分享（里程碑 8）：/api/v1/stats、/api/v1/dreams/{id}/share
 * ---------------------------------------------------------------------------
 */

/** 分享渠道（share_card_create 事件的 props.channel 口径） */
export type ShareChannel = 'copy_link' | 'social' | 'other'

/** 分享卡片（ShareCardOut）：dream_id 唯一 → 同梦境幂等复用同一 token */
export interface ShareCard {
  id: string
  dream_id: string
  token: string
  language: string
  theme: string
  /** 公开落地页链接（{app_base_url}/s/{token}） */
  share_url: string
  /** 1200×630 OG 卡片图链接（{app_base_url}/static/share/{token}.png） */
  image_url: string
  created_at: string
}

/** 热力图单日聚合（HeatmapDay，用户时区自然日） */
export interface HeatmapDay {
  /** YYYY-MM-DD（用户时区） */
  date: string
  count: number
  avg_intensity: number
  max_intensity: number
  dominant_emotion: string | null
}

/** 情绪热力图响应（HeatmapOut） */
export interface HeatmapResponse {
  timezone: string
  start_date: string
  end_date: string
  days: HeatmapDay[]
}

/** 热力图单日下钻响应（HeatmapDayDetailOut） */
export interface HeatmapDayDetail {
  date: string
  total: number
  dreams: Dream[]
}

/*
 * ---------------------------------------------------------------------------
 * 账号数据控制（A1）：/api/v1/account
 * ---------------------------------------------------------------------------
 */

/** 账号注销响应（POST /api/v1/account/delete；软删除，30 天冷静期） */
export interface AccountDeleteResult {
  status: string
  deleted_at: string
}

/*
 * ---------------------------------------------------------------------------
 * 多轮追问（A2）：/api/v1/analyses/{id}/messages（SSE 流式）
 * ---------------------------------------------------------------------------
 */

/** 追问消息（AnalysisMessageOut；safety_flag：null / "language"） */
export interface AnalysisMessage {
  id: string
  role: string
  content: string
  safety_flag: string | null
  created_at: string
}

/** 追问 SSE 事件（服务端 data: JSON 帧；delta 增量 / replace 覆盖 / done 收尾 / error 失败） */
export type FollowUpStreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'replace'; text: string }
  | { type: 'done'; message_id: string; round: number; safety_flag: string | null }
  | { type: 'error'; code: string }
