/**
 * 梦境社区相关 API
 */
import { request, API_PREFIX } from './client'
import type {
  CommunityFeedResponse, CommunityFeedTab, CommunityCardDetail,
  InteractionToggleResult, CommunityComment, CommunityCommentCreateOut,
  CommunityReportInput, CommunityReportOut,
  CommunitySettings, CommunitySettingsUpdate,
} from '@/types'

const COMMUNITY_API = `${API_PREFIX}/community`

export const communityApi = {
  feed: (tab: CommunityFeedTab = 'latest', page = 1, pageSize = 20, tag?: string) => {
    const query = new URLSearchParams({
      tab, page: String(page), page_size: String(pageSize),
    })
    if (tag) query.set('tag', tag)
    return request<CommunityFeedResponse>(`${COMMUNITY_API}/feed?${query.toString()}`, { auth: true })
  },

  cardDetail: (dreamId: string) =>
    request<CommunityCardDetail>(`${COMMUNITY_API}/cards/${encodeURIComponent(dreamId)}`, { auth: true }),

  toggleLike: (dreamId: string) =>
    request<InteractionToggleResult>(`${COMMUNITY_API}/cards/${encodeURIComponent(dreamId)}/like`, {
      method: 'POST', auth: true,
    }),

  toggleFavorite: (dreamId: string) =>
    request<InteractionToggleResult>(`${COMMUNITY_API}/cards/${encodeURIComponent(dreamId)}/favorite`, {
      method: 'POST', auth: true,
    }),

  comments: (dreamId: string) =>
    request<CommunityComment[]>(`${COMMUNITY_API}/cards/${encodeURIComponent(dreamId)}/comments`, { auth: true }),

  createComment: (dreamId: string, content: string) =>
    request<CommunityCommentCreateOut>(`${COMMUNITY_API}/cards/${encodeURIComponent(dreamId)}/comments`, {
      method: 'POST', body: { content }, auth: true,
    }),

  report: (payload: CommunityReportInput) =>
    request<CommunityReportOut>(`${COMMUNITY_API}/reports`, { method: 'POST', body: payload, auth: true }),

  settings: () => request<CommunitySettings>(`${COMMUNITY_API}/settings`, { auth: true }),

  updateSettings: (payload: CommunitySettingsUpdate) =>
    request<CommunitySettings>(`${COMMUNITY_API}/settings`, { method: 'PUT', body: payload, auth: true }),
}