/**
 * 与后端 API 契约对应的共享类型定义（移植自 web 前端）。
 * 字段与 backend/app/schemas/ 下的 Pydantic 模型一一对应。
 */

// ==================== Auth ====================

export interface Consents {
  terms_of_service: boolean
  privacy_policy: boolean
  age_declaration: boolean
}

export interface RegisterPayload {
  email: string
  password: string
  birth_year: number
  country: string
  timezone: string
  consents: Consents
  referrer_share_token?: string
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
}

export type UserStatus = 'active' | 'pending_verification' | 'banned'

export interface User {
  id: string
  email: string
  status: UserStatus
  birth_year?: number
  country?: string
  timezone?: string
  created_at?: string
  community_default_public?: boolean
  display_name?: string | null
  anonymous_alias?: string | null
}

export interface RegisterResult extends User {
  access_token?: string | null
  refresh_token?: string | null
  token_type?: string | null
}

// ==================== Dreams ====================

export const EMOTIONS = [
  'happy', 'anxious', 'confused', 'sad', 'fearful', 'calm',
  'excited', 'angry', 'surprised', 'lonely', 'loved', 'grateful',
  'surreal', 'helpless', 'curious', 'proud', 'guilty', 'numb',
  'ashamed', 'disgusted', 'jealous', 'awe', 'detached', 'determined',
] as const

export type Emotion = (typeof EMOTIONS)[number]

export type DreamSource = 'manual' | 'voice'
export type DreamVisibility = 'community' | 'private'

export interface DreamFragment {
  id: string
  text: string
  keywords: string[]
  position: number
}

export interface DreamFragmentInput {
  text: string
  keywords?: string[]
}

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

export interface DreamListResponse {
  items: Dream[]
  total: number
  page: number
  page_size: number
}

// ==================== Tags & Emotions ====================

export type PresetTagCategory = 'scenario' | 'entity' | 'setting'

export interface PresetTag {
  name: string
  category: PresetTagCategory
}

export interface PresetTagListResponse {
  tags: PresetTag[]
}

export interface MyTagsResponse {
  tags: string[]
}

export interface MyEmotionsResponse {
  emotions: string[]
}

export interface SuggestTagsResponse {
  tags: string[]
}

export interface TranscribeResult {
  transcript: string
  provider: string
}

export interface GuidedQuestionsInput {
  emotion_primary: Emotion
  emotion_intensity: number
  keywords: string[]
}

export interface GuidedQuestionsResponse {
  questions: string[]
}

// ==================== Safety ====================

export type SafetyFlagType = 'self_harm' | 'violence' | 'trauma' | 'distress'

export interface ReferralResource {
  name: string
  contact: string
  url: string
  region_label: string
}

export interface SafetyReferralsResponse {
  event_id: string
  flag_type: SafetyFlagType
  referrals: ReferralResource[]
}

// ==================== Analysis ====================

export type AnalysisLensTrack = 'psychology' | 'neuroscience' | 'symbolic' | 'metaphysical'

export interface AnalysisLens {
  lens_id: string
  track: AnalysisLensTrack
  label: string
  hypothesis: string
  confidence: 'low' | 'medium' | 'high'
  evidence?: string[]
  sources?: { title: string; note: string }[]
}

export interface AnalysisTheme {
  name: string
  weight: 'low' | 'medium' | 'high'
  summary: string
}

export interface AnalysisSymbol {
  name: string
  personal_meaning: string
  cultural_meaning: string
}

export interface FortuneAspect {
  area: 'emotion' | 'relationship' | 'career' | 'health_lifestyle' | 'wealth'
  hint: string
  timeframe: string
}

export interface FortuneHint {
  tone: 'positive' | 'neutral' | 'caution'
  aspects: FortuneAspect[]
}

export interface WakingLifeLink {
  anchor: string
  link: string
}

export interface AnalysisSafetyBlock {
  flag: SafetyFlagType | 'none'
  flag_type: string | null
  handled: boolean
}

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
  language: string
  created_at: string
  is_stale: boolean
}

export interface AnalysisFeedbackInput {
  helpful: boolean
  reason_code?: string | null
}

export interface AnalysisFeedbackOut {
  analysis_id: string
  helpful: boolean
  reason_code: string | null
}

// ==================== Community ====================

export type CommunityFeedTab = 'latest' | 'most_liked' | 'favorites'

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
  resonance_count: number
}

export interface CommunityFeedResponse {
  items: CommunityCard[]
  total: number
  page: number
  page_size: number
}

export interface CommunityComment {
  id: string
  content: string
  author_alias: string
  created_at: string
}

export interface CommunityCommentCreateOut extends CommunityComment {
  status: string
}

export interface CommunityCardDetail extends CommunityCard {
  content_blurred: string
  comments: CommunityComment[]
}

export interface InteractionToggleResult {
  liked: boolean
  count: number
}

export const REPORT_REASON_CODES = [
  'spam', 'abuse', 'sexual_content', 'violence', 'privacy', 'other',
] as const

export type ReportReasonCode = (typeof REPORT_REASON_CODES)[number]

export interface CommunityReportInput {
  target_type: 'dream' | 'comment'
  dream_id?: string | null
  comment_id?: string | null
  reason_code: ReportReasonCode
  reason_detail?: string | null
}

export interface CommunityReportOut {
  id: string
  status: string
}

export interface CommunitySettings {
  community_default_public: boolean
  display_name: string | null
  anonymous_alias: string
  alias_rotated_at: string | null
}

export interface CommunitySettingsUpdate {
  community_default_public?: boolean
  display_name?: string | null
}

// ==================== Heatmap & Share ====================

export type ShareChannel = 'copy_link' | 'social' | 'other'

export interface ShareCard {
  id: string
  dream_id: string
  token: string
  language: string
  theme: string
  share_url: string
  image_url: string
  created_at: string
}

export interface HeatmapDay {
  date: string
  count: number
  avg_intensity: number
  max_intensity: number
  dominant_emotion: string | null
}

export interface HeatmapResponse {
  timezone: string
  start_date: string
  end_date: string
  days: HeatmapDay[]
}

export interface HeatmapDayDetail {
  date: string
  total: number
  dreams: Dream[]
}

// ==================== Account ====================

export interface AccountDeleteResult {
  status: string
  deleted_at: string
}

// ==================== Follow-up ====================

export interface AnalysisMessage {
  id: string
  role: string
  content: string
  safety_flag: string | null
  created_at: string
}

export type FollowUpStreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'replace'; text: string }
  | { type: 'done'; message_id: string; round: number; safety_flag: string | null }
  | { type: 'error'; code: string }