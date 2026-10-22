/**
 * API 层：
 * - 统一请求封装，自动附带 Authorization 头；
 * - 401 时单飞（single-flight）刷新 token 并重放原请求；
 * - 刷新失败则清空会话并跳转 /login；
 * - ensureFreshSession()：进入关键流程前按 JWT exp 主动续期，避免表单填完才撞 401；
 * - 邮箱验证接口（GET /verify-email）返回 HTML，不在 /api/v1 下，特殊透传。
 */
import { useAuthStore } from '@/stores/auth'
import i18n, { SUPPORTED_LANGUAGES } from '@/i18n'
import type {
  AccountDeleteResult,
  Analysis,
  AnalysisFeedbackInput,
  AnalysisFeedbackOut,
  AnalysisMessage,
  CommunityCardDetail,
  CommunityComment,
  CommunityCommentCreateOut,
  CommunityFeedResponse,
  CommunityFeedTab,
  CommunityReportInput,
  CommunityReportOut,
  CommunitySettings,
  CommunitySettingsUpdate,
  Dream,
  DreamInput,
  DreamListResponse,
  DreamUpdateInput,
  FollowUpStreamEvent,
  GuidedQuestionsInput,
  GuidedQuestionsResponse,
  HeatmapDayDetail,
  HeatmapResponse,
  InteractionToggleResult,
  MyEmotionsResponse,
  MyTagsResponse,
  PresetTagListResponse,
  RegisterPayload,
  RegisterResult,
  SafetyReferralsResponse,
  ShareCard,
  ShareChannel,
  SuggestTagsResponse,
  TokenPair,
  TranscribeResult,
  User,
} from '@/types'

/** 后端错误：FastAPI 统一返回 { detail: ... }（detail 可为字符串或 Pydantic 校验数组） */
export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown, message?: string) {
    super(message ?? (typeof detail === 'string' ? detail : 'Request failed'))
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

const API_BASE = '/api/v1'

interface RequestOptions {
  method?: string
  /** JSON 请求体 */
  body?: unknown
  /** 是否附带 Authorization 头（默认 false） */
  auth?: boolean
  /** OAuth2 表单（application/x-www-form-urlencoded） */
  form?: URLSearchParams
  /** multipart 表单（FormData；不手动设置 Content-Type，让浏览器自动携带 boundary） */
  formData?: FormData
  /** 401 后是否允许刷新并重放（防止重放再 401 时死循环） */
  retryOn401?: boolean
}

/** 模块级单飞刷新 Promise：并发 401 时只触发一次刷新请求 */
let refreshPromise: Promise<boolean> | null = null

/** 用 refresh_token 换取新的 token 对；失败则清会话并跳登录页 */
async function doRefresh(): Promise<boolean> {
  const { refreshToken, setSession, clear } = useAuthStore.getState()
  if (!refreshToken) return false

  const res = await fetch(`${API_BASE}/auth/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })

  if (!res.ok) {
    // 刷新失败：会话彻底失效（refresh token 轮换后旧 token 已不可用）
    clear()
    window.location.assign('/login')
    return false
  }

  const tokens = (await res.json()) as TokenPair
  // 保留既有 user，仅更新 token 对
  setSession(tokens, useAuthStore.getState().user)
  return true
}

/**
 * 单飞刷新（并发共享）：同一时刻只发一次 /auth/refresh。
 * 刷新过程自身抛错（网络抖动、响应解析失败）时按"未刷新"处理并转成
 * ApiError 401，避免裸 TypeError 直接冒泡到 UI——此时不清会话，
 * 用户重试保存即可。返回 true 表示拿到了新 token 对。
 */
async function refreshOnce(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = doRefresh()
      .catch(() => false)
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

/** 从 JWT payload 解出 exp（毫秒时间戳）；解析失败返回 null（不视为过期） */
function getTokenExpMs(token: string): number | null {
  try {
    const payload = token.split('.')[1]
    if (!payload) return null
    const json = atob(payload.replace(/-/g, '+').replace(/_/g, '/'))
    const exp = JSON.parse(json)?.exp
    return typeof exp === 'number' ? exp * 1000 : null
  } catch {
    return null
  }
}

/** 提前刷新阈值：access token 距过期不足 1 分钟即视为"即将过期"，主动续期 */
const FRESH_THRESHOLD_MS = 60_000

/**
 * 主动会话校验：进入关键流程（如记录梦境）前调用。
 * - 无 token → false（交给路由守卫）；
 * - access token 距过期不足 1 分钟（或已过期）→ 单飞刷新续期；
 * - 刷新失败时 doRefresh 已清会话并跳登录页，用户不会白填表单。
 * 返回 true 表示当前会话可用于随后的请求。
 */
export async function ensureFreshSession(): Promise<boolean> {
  const { accessToken } = useAuthStore.getState()
  if (!accessToken) return false
  const expMs = getTokenExpMs(accessToken)
  if (expMs !== null && expMs - Date.now() > FRESH_THRESHOLD_MS) return true
  return refreshOnce()
}

/** 通用请求方法 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, auth = false, form, formData, retryOn401 = true } = options

  const headers: Record<string, string> = {}
  if (form) {
    headers['Content-Type'] = 'application/x-www-form-urlencoded'
  } else if (!formData && body !== undefined) {
    // 携带 formData 时不设置 Content-Type，由浏览器自动生成 multipart boundary
    headers['Content-Type'] = 'application/json'
  }
  if (auth) {
    const { accessToken } = useAuthStore.getState()
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  }

  const res = await fetch(path, {
    method,
    headers,
    body: form
      ? form.toString()
      : formData ?? (body !== undefined ? JSON.stringify(body) : undefined),
  })

  // 401：尝试单飞刷新后重放一次
  if (res.status === 401 && auth && retryOn401) {
    if (await refreshOnce()) {
      return request<T>(path, { ...options, retryOn401: false })
    }
    throw new ApiError(401, 'session_expired')
  }

  // 204 No Content（如 logout）
  if (res.status === 204) {
    return undefined as T
  }

  // 先取文本再解析，容错非 JSON 响应
  const text = await res.text()
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text
    }
  }

  if (!res.ok) {
    // FastAPI 错误格式：{ detail: string | Array<...> }
    const detail =
      data !== null && typeof data === 'object' && 'detail' in (data as Record<string, unknown>)
        ? (data as Record<string, unknown>).detail
        : data
    throw new ApiError(res.status, detail)
  }

  return data as T
}

/** 认证相关 API 的语义化封装 */
export const authApi = {
  /**
   * 注册（POST /api/v1/auth/register，返回 201）。
   * 错误：422 "age_gate_failed" / "consents_required" / "invalid_timezone"；409 "email_already_registered"。
   * dev 下 email_auto_verify=true 时响应直接附带 token 对，客户端可进入应用。
   */
  register: (payload: RegisterPayload) =>
    request<RegisterResult>(`${API_BASE}/auth/register`, { method: 'POST', body: payload }),

  /** 登录：OAuth2 密码模式表单（username 即 email；403 "email_not_verified" / "account_banned"；401 凭证错误） */
  login: (form: URLSearchParams) =>
    request<TokenPair>(`${API_BASE}/auth/login`, { method: 'POST', form }),

  /** 登出：Bearer 头 + refresh_token 请求体，返回 204（幂等） */
  logout: (refreshToken: string) =>
    request<void>(`${API_BASE}/auth/logout`, {
      method: 'POST',
      auth: true,
      body: { refresh_token: refreshToken },
    }),

  /** 当前用户信息 */
  me: () => request<User>(`${API_BASE}/auth/me`, { auth: true }),

  /**
   * 邮箱验证：GET /verify-email?token=...
   * 注意该接口挂在根路径（不在 /api/v1 下），且返回 HTML 页面而非 JSON，直接透传原始 Response。
   */
  verifyEmail: (token: string): Promise<Response> =>
    fetch(`/verify-email?token=${encodeURIComponent(token)}`),
}

/*
 * ---------------------------------------------------------------------------
 * 梦境记录相关 API（里程碑 4）
 * ---------------------------------------------------------------------------
 */

/** 创建梦境记录（POST /api/v1/dreams；201 返回 DreamOut；422 record_too_short） */
export function createDream(payload: DreamInput): Promise<Dream> {
  return request<Dream>(`${API_BASE}/dreams`, { method: 'POST', body: payload, auth: true })
}

/** 获取梦境列表（GET /api/v1/dreams?page=&page_size=；created_at 倒序；page_size 最大 50） */
export function listDreams(page = 1, pageSize = 20): Promise<DreamListResponse> {
  return request<DreamListResponse>(`${API_BASE}/dreams?page=${page}&page_size=${pageSize}`, {
    auth: true,
  })
}

/** 获取单个梦境详情（GET /api/v1/dreams/{id}；不存在时 404） */
export function getDream(id: string): Promise<Dream> {
  return request<Dream>(`${API_BASE}/dreams/${encodeURIComponent(id)}`, { auth: true })
}

/** 更新梦境（PATCH /api/v1/dreams/{id}，部分字段可选） */
export function updateDream(id: string, payload: DreamUpdateInput): Promise<Dream> {
  return request<Dream>(`${API_BASE}/dreams/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: payload,
    auth: true,
  })
}

/** 删除梦境（DELETE /api/v1/dreams/{id}，返回 204） */
export async function deleteDream(id: string): Promise<void> {
  await request<void>(`${API_BASE}/dreams/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    auth: true,
  })
}

/** 获取预设关键词标签（GET /api/v1/tags/preset，无需登录） */
export function getPresetTags(): Promise<PresetTagListResponse> {
  return request<PresetTagListResponse>(`${API_BASE}/tags/preset`)
}

/** 我的常用关键词（GET /api/v1/tags/mine，需登录；含自定义词） */
export function getMyTags(): Promise<MyTagsResponse> {
  return request<MyTagsResponse>(`${API_BASE}/tags/mine`, { auth: true })
}

/** 我的常用情绪（GET /api/v1/emotions/mine，需登录；按使用频次降序） */
export function getMyEmotions(): Promise<MyEmotionsResponse> {
  return request<MyEmotionsResponse>(`${API_BASE}/emotions/mine`, { auth: true })
}

/** 关键词推荐（POST /api/v1/tags/suggest，无需登录） */
export function suggestTags(text: string): Promise<SuggestTagsResponse> {
  return request<SuggestTagsResponse>(`${API_BASE}/tags/suggest`, { method: 'POST', body: { text } })
}

/** 语音转写（POST /api/v1/asr/transcribe；multipart 字段 file + duration_sec） */
export function transcribeAudio(file: Blob, durationSec: number): Promise<TranscribeResult> {
  // FormData 不手动设置 Content-Type，由浏览器自动携带 multipart boundary
  const formData = new FormData()
  formData.append('file', file)
  formData.append('duration_sec', String(durationSec))
  return request<TranscribeResult>(`${API_BASE}/asr/transcribe`, {
    method: 'POST',
    formData,
    auth: true,
  })
}

/**
 * 依据所选情绪/关键词实时生成引导问题（POST /api/v1/questions/guided，需登录）。
 * 关键词至少 1 个——只选情绪（无关键词）时前端直接用通用问题，无需调用本接口；
 * 服务端 AI 失败时返回空数组，前端同样回退通用问题。
 */
export function getGuidedQuestions(input: GuidedQuestionsInput): Promise<GuidedQuestionsResponse> {
  const query = new URLSearchParams({ language: contentLanguage() })
  return request<GuidedQuestionsResponse>(`${API_BASE}/questions/guided?${query.toString()}`, {
    method: 'POST',
    auth: true,
    body: input,
  })
}

/*
 * ---------------------------------------------------------------------------
 * 安全链路相关 API（里程碑 5）
 * ---------------------------------------------------------------------------
 */

/**
 * 危机转介资源（GET /api/v1/safety/referrals?dream_id=&country=，需 Bearer 头）。
 * 404 表示梦境非本人或不满足高风险条件 —— 调用方（危机卡片）静默降级，不弹错误。
 */
export function getSafetyReferrals(
  dreamId: string,
  country = 'US',
): Promise<SafetyReferralsResponse> {
  return request<SafetyReferralsResponse>(
    `${API_BASE}/safety/referrals?dream_id=${encodeURIComponent(dreamId)}&country=${encodeURIComponent(country)}`,
    { auth: true },
  )
}

/** 确认安全事件（POST /api/v1/safety/events/{event_id}/ack，返回 204 无响应体） */
export async function ackSafetyEvent(eventId: string): Promise<void> {
  await request<void>(`${API_BASE}/safety/events/${encodeURIComponent(eventId)}/ack`, {
    method: 'POST',
    auth: true,
  })
}

/*
 * ---------------------------------------------------------------------------
 * 梦境解读相关 API（里程碑 6）
 * ---------------------------------------------------------------------------
 */

/**
 * 内容语言：AI 解读/追问输出的自由文本语言，取当前 UI 语言（仅限受支持集合）。
 * 与 UI 文案的 i18n 解耦——服务端按此参数归一化后快照进 dream_analyses.language。
 */
export function contentLanguage(): string {
  return SUPPORTED_LANGUAGES.some((l) => l.code === i18n.language)
    ? i18n.language
    : SUPPORTED_LANGUAGES[0].code
}

/** 语言 → 危机转介资源国家码（服务端 referral_resources 按 country 精确匹配） */
const LANGUAGE_REFERRAL_COUNTRY: Record<string, string> = {
  'en-US': 'US',
  'zh-CN': 'CN',
  'ja-JP': 'JP',
}

/**
 * 危机转介国家码：按当前 UI 语言推导（en-US→US / zh-CN→CN / ja-JP→JP）。
 * 语言与所在地不一致的情形暂不细分（如英语用户在日本），按语言近似即可；
 * 未知语言回退 US，与 getSafetyReferrals 的默认值一致。
 */
export function referralCountry(): string {
  return LANGUAGE_REFERRAL_COUNTRY[contentLanguage()] ?? 'US'
}

/**
 * 发起解读（POST /api/v1/dreams/{dream_id}/analysis，返回 202 与 pending 解读）。
 * 409 "analysis_exists"：已有进行中/现行解读（幂等：调用方应改走查询）；
 * 429 "analysis_quota_exceeded"：当日/当月配额用尽。
 */
export function requestAnalysis(dreamId: string): Promise<Analysis> {
  const query = new URLSearchParams({ language: contentLanguage() })
  return request<Analysis>(
    `${API_BASE}/dreams/${encodeURIComponent(dreamId)}/analysis?${query.toString()}`,
    { method: 'POST', auth: true },
  )
}

/**
 * 重新生成（POST /api/v1/dreams/{dream_id}/analysis/regenerate，返回 202，不占新配额）。
 * 409 "no_analysis_to_regenerate"：尚无解读；409 "analysis_in_progress"：已有解读在生成中。
 */
export function regenerateAnalysis(dreamId: string): Promise<Analysis> {
  const query = new URLSearchParams({ language: contentLanguage() })
  return request<Analysis>(
    `${API_BASE}/dreams/${encodeURIComponent(dreamId)}/analysis/regenerate?${query.toString()}`,
    { method: 'POST', auth: true },
  )
}

/** 查询现行解读（GET /api/v1/dreams/{dream_id}/analysis；尚无解读 404 "analysis_not_found"） */
export function getAnalysis(dreamId: string): Promise<Analysis> {
  return request<Analysis>(`${API_BASE}/dreams/${encodeURIComponent(dreamId)}/analysis`, {
    auth: true,
  })
}

/** 满意度反馈（POST /api/v1/analyses/{analysis_id}/feedback，同人同解读幂等 upsert，返回 200） */
export function submitAnalysisFeedback(
  analysisId: string,
  payload: AnalysisFeedbackInput,
): Promise<AnalysisFeedbackOut> {
  return request<AnalysisFeedbackOut>(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/feedback`,
    { method: 'POST', body: payload, auth: true },
  )
}

/*
 * ---------------------------------------------------------------------------
 * 梦境社区相关 API（里程碑 7）：/api/v1/community
 * ---------------------------------------------------------------------------
 */

/**
 * 社区信息流（GET /api/v1/community/feed）。
 * 公开卡片分页（latest / most_liked / favorites），含互动计数、共鸣数与本人互动状态。
 */
export function getCommunityFeed(params: {
  tab?: CommunityFeedTab
  page?: number
  pageSize?: number
  tag?: string
}): Promise<CommunityFeedResponse> {
  const query = new URLSearchParams({
    tab: params.tab ?? 'latest',
    page: String(params.page ?? 1),
    page_size: String(params.pageSize ?? 20),
  })
  if (params.tag) query.set('tag', params.tag)
  return request<CommunityFeedResponse>(`${API_BASE}/community/feed?${query.toString()}`, {
    auth: true,
  })
}

/**
 * 卡片详情 + 评论列表（GET /api/v1/community/cards/{dream_id}）。
 * 404 "card_not_found"：卡片不在社区可见口径（私有/高风险/已下架/已删除）。
 */
export function getCommunityCard(dreamId: string): Promise<CommunityCardDetail> {
  return request<CommunityCardDetail>(
    `${API_BASE}/community/cards/${encodeURIComponent(dreamId)}`,
    { auth: true },
  )
}

/** 共鸣（点赞）toggle（POST /api/v1/community/cards/{dream_id}/like，幂等） */
export function toggleCommunityLike(dreamId: string): Promise<InteractionToggleResult> {
  return request<InteractionToggleResult>(
    `${API_BASE}/community/cards/${encodeURIComponent(dreamId)}/like`,
    { method: 'POST', auth: true },
  )
}

/** 收藏 toggle（POST /api/v1/community/cards/{dream_id}/favorite，幂等；响应同样返回 liked 键） */
export function toggleCommunityFavorite(dreamId: string): Promise<InteractionToggleResult> {
  return request<InteractionToggleResult>(
    `${API_BASE}/community/cards/${encodeURIComponent(dreamId)}/favorite`,
    { method: 'POST', auth: true },
  )
}

/** 评论列表（GET /api/v1/community/cards/{dream_id}/comments，仅 normal 状态，时间正序） */
export function listCommunityComments(dreamId: string): Promise<CommunityComment[]> {
  return request<CommunityComment[]>(
    `${API_BASE}/community/cards/${encodeURIComponent(dreamId)}/comments`,
    { auth: true },
  )
}

/**
 * 发表评论（POST /api/v1/community/cards/{dream_id}/comments，201 返回 CommentCreateOut）。
 * AI 双通道审核：命中 → status=pending_review（不公开展示，前端需提示审核中）。
 */
export function createCommunityComment(
  dreamId: string,
  content: string,
): Promise<CommunityCommentCreateOut> {
  return request<CommunityCommentCreateOut>(
    `${API_BASE}/community/cards/${encodeURIComponent(dreamId)}/comments`,
    { method: 'POST', body: { content }, auth: true },
  )
}

/**
 * 提交举报（POST /api/v1/community/reports，201 返回 ReportOut；处置由后台 AI 复审异步完成）。
 * 404 "report_target_not_found"：目标不可见或非 normal；409 "report_already_submitted"：同人同目标去重。
 */
export function submitCommunityReport(
  payload: CommunityReportInput,
): Promise<CommunityReportOut> {
  return request<CommunityReportOut>(`${API_BASE}/community/reports`, {
    method: 'POST',
    body: payload,
    auth: true,
  })
}

/** 社区设置（GET /api/v1/community/settings，含惰性分配的匿名标识） */
export function getCommunitySettings(): Promise<CommunitySettings> {
  return request<CommunitySettings>(`${API_BASE}/community/settings`, { auth: true })
}

/** 更新社区设置（PUT /api/v1/community/settings；关闭公开默认会批量下架历史公开卡片） */
export function updateCommunitySettings(
  payload: CommunitySettingsUpdate,
): Promise<CommunitySettings> {
  return request<CommunitySettings>(`${API_BASE}/community/settings`, {
    method: 'PUT',
    body: payload,
    auth: true,
  })
}

/*
 * ---------------------------------------------------------------------------
 * 情绪热力图与分享相关 API（里程碑 8）：/api/v1/stats、/api/v1/dreams/{id}/share
 * ---------------------------------------------------------------------------
 */

/**
 * 创建分享卡片（POST /api/v1/dreams/{dream_id}/share；201 新建 / 200 幂等复用）。
 * 403 "share_not_allowed"：高风险或已下架梦境不可分享；404 "dream_not_found"。
 * theme 为当前用户主题快照，落地页按此着色。
 * language 取当前内容语言（= 界面语言）：卡片文案 / 情绪名 / 暴击句与落地页固定文案
 * 均按此本地化，保证「英文界面分享出英文卡片」。
 */
export function createShareCard(
  dreamId: string,
  channel: ShareChannel = 'copy_link',
  theme?: string,
): Promise<ShareCard> {
  const query = new URLSearchParams({ language: contentLanguage() })
  return request<ShareCard>(
    `${API_BASE}/dreams/${encodeURIComponent(dreamId)}/share?${query.toString()}`,
    {
      method: 'POST',
      body: { channel, theme },
      auth: true,
    },
  )
}

/** 情绪热力图（GET /api/v1/stats/emotion-heatmap?months=，按用户时区自然日聚合） */
export function getEmotionHeatmap(months = 3): Promise<HeatmapResponse> {
  return request<HeatmapResponse>(`${API_BASE}/stats/emotion-heatmap?months=${months}`, {
    auth: true,
  })
}

/** 热力图单日下钻（GET /api/v1/stats/heatmap/{YYYY-MM-DD}，用户时区当日梦境列表） */
export function getHeatmapDay(day: string): Promise<HeatmapDayDetail> {
  return request<HeatmapDayDetail>(`${API_BASE}/stats/heatmap/${encodeURIComponent(day)}`, {
    auth: true,
  })
}

/*
 * ---------------------------------------------------------------------------
 * 账号数据控制（A1）：/api/v1/account
 * ---------------------------------------------------------------------------
 */

/**
 * 全量个人数据导出（GET /api/v1/account/export，返回 JSON 对象）。
 * 服务端附带 Content-Disposition 附件头；这里直接取 JSON，
 * 由调用方（Dashboard）转 Blob 触发浏览器下载。
 */
export function exportAccountData(): Promise<Record<string, unknown>> {
  return request<Record<string, unknown>>(`${API_BASE}/account/export`, { auth: true })
}

/**
 * 账号注销（POST /api/v1/account/delete）：软删除，社区/分享即时下架 + 撤销全部会话。
 * 成功后客户端必须清空本地会话（token 已全部失效）。
 */
export function deleteAccount(): Promise<AccountDeleteResult> {
  return request<AccountDeleteResult>(`${API_BASE}/account/delete`, { method: 'POST', auth: true })
}

/**
 * 更新社区展示名（PATCH /api/v1/account/display-name）。
 */
export function updateDisplayName(displayName: string): Promise<User> {
  return request<User>(`${API_BASE}/account/display-name`, {
    method: 'PATCH',
    body: { display_name: displayName },
    auth: true,
  })
}

/*
 * ---------------------------------------------------------------------------
 * 多轮追问（A2）：/api/v1/analyses/{id}/messages（SSE 流式）
 * ---------------------------------------------------------------------------
 */

/** 追问历史（GET /api/v1/analyses/{analysis_id}/messages，时间升序） */
export function listFollowUpMessages(analysisId: string): Promise<AnalysisMessage[]> {
  return request<AnalysisMessage[]>(
    `${API_BASE}/analyses/${encodeURIComponent(analysisId)}/messages`,
    { auth: true },
  )
}

/**
 * 发送追问并消费 SSE 流（POST /api/v1/analyses/{analysis_id}/messages）。
 * - 预检错误以 ApiError 抛出：404 analysis_not_found / 409 analysis_not_ready /
 *   422 empty_question|safety_blocked / 429 rate_limited（此时用户消息未落库）；
 * - 流式事件经 onEvent 逐帧回调：delta 增量 / replace 覆盖 / done 收尾 /
 *   error llm_unavailable（此时用户消息已落库，可原问题重试）；
 * - 401 时单飞刷新后重放一次（与 request 的刷新语义一致）。
 */
export async function streamFollowUpReply(
  analysisId: string,
  content: string,
  onEvent: (event: FollowUpStreamEvent) => void,
): Promise<void> {
  const doFetch = (token: string | null) =>
    fetch(`${API_BASE}/analyses/${encodeURIComponent(analysisId)}/messages`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ content }),
    })

  let res = await doFetch(useAuthStore.getState().accessToken)
  if (res.status === 401) {
    if (await refreshOnce()) {
      res = await doFetch(useAuthStore.getState().accessToken)
    }
  }

  if (!res.ok) {
    const text = await res.text()
    let detail: unknown = null
    if (text) {
      try {
        detail = JSON.parse(text)
      } catch {
        detail = text
      }
    }
    if (detail !== null && typeof detail === 'object' && 'detail' in (detail as Record<string, unknown>)) {
      detail = (detail as Record<string, unknown>).detail
    }
    throw new ApiError(res.status, detail)
  }

  const reader = res.body?.getReader()
  if (!reader) throw new ApiError(500, 'stream_unavailable')

  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    // SSE 帧以空行分隔；服务端每帧形如 "data: {...}\n\n"
    let sep: number
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const frame = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const dataLine = frame.split('\n').find((line) => line.startsWith('data: '))
      if (!dataLine) continue
      try {
        onEvent(JSON.parse(dataLine.slice(6)) as FollowUpStreamEvent)
      } catch {
        /* 忽略无法解析的帧 */
      }
    }
  }
}
