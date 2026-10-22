/**
 * 统计、分享、账号相关 API
 */
import { request, API_PREFIX } from './client'
import type {
  HeatmapResponse, HeatmapDayDetail, ShareCard, ShareChannel,
  AccountDeleteResult, User, SafetyReferralsResponse,
} from '@/types'

/** 情绪热力图 */
export const statsApi = {
  heatmap: (months = 3) =>
    request<HeatmapResponse>(`${API_PREFIX}/stats/emotion-heatmap?months=${months}`, { auth: true }),

  heatmapDay: (day: string) =>
    request<HeatmapDayDetail>(`${API_PREFIX}/stats/heatmap/${encodeURIComponent(day)}`, { auth: true }),
}

/** 分享卡片 */
export const shareApi = {
  create: (dreamId: string, channel: ShareChannel = 'copy_link', theme?: string, language?: string) =>
    request<ShareCard>(
      `${API_PREFIX}/dreams/${encodeURIComponent(dreamId)}/share?language=${encodeURIComponent(language ?? 'zh-CN')}`,
      { method: 'POST', body: { channel, theme }, auth: true },
    ),
}

/** 账号管理 */
export const accountApi = {
  exportData: () => request<Record<string, unknown>>(`${API_PREFIX}/account/export`, { auth: true }),

  delete: () => request<AccountDeleteResult>(`${API_PREFIX}/account/delete`, { method: 'POST', auth: true }),

  updateDisplayName: (displayName: string) =>
    request<User>(`${API_PREFIX}/account/display-name`, {
      method: 'PATCH', body: { display_name: displayName }, auth: true,
    }),
}

/** 安全转介 */
export const safetyApi = {
  referrals: (dreamId: string, country = 'CN') =>
    request<SafetyReferralsResponse>(
      `${API_PREFIX}/safety/referrals?dream_id=${encodeURIComponent(dreamId)}&country=${encodeURIComponent(country)}`,
      { auth: true },
    ),

  ackEvent: (eventId: string) =>
    request<void>(`${API_PREFIX}/safety/events/${encodeURIComponent(eventId)}/ack`, {
      method: 'POST', auth: true,
    }),
}