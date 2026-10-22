/**
 * 梦境记录相关 API
 */
import { request, API_PREFIX } from './client'
import type {
  Dream, DreamInput, DreamListResponse, DreamUpdateInput,
  GuidedQuestionsInput, GuidedQuestionsResponse,
  SuggestTagsResponse, TranscribeResult,
  PresetTagListResponse, MyTagsResponse, MyEmotionsResponse,
} from '@/types'

export const dreamsApi = {
  list: (page = 1, pageSize = 20) =>
    request<DreamListResponse>(`${API_PREFIX}/dreams?page=${page}&page_size=${pageSize}`, { auth: true }),

  get: (id: string) =>
    request<Dream>(`${API_PREFIX}/dreams/${encodeURIComponent(id)}`, { auth: true }),

  create: (payload: DreamInput) =>
    request<Dream>(`${API_PREFIX}/dreams`, { method: 'POST', body: payload, auth: true }),

  update: (id: string, payload: DreamUpdateInput) =>
    request<Dream>(`${API_PREFIX}/dreams/${encodeURIComponent(id)}`, { method: 'PATCH', body: payload, auth: true }),

  delete: (id: string) =>
    request<void>(`${API_PREFIX}/dreams/${encodeURIComponent(id)}`, { method: 'DELETE', auth: true }),
}

/** Tags */
export const tagsApi = {
  preset: () => request<PresetTagListResponse>(`${API_PREFIX}/tags/preset`),
  mine: () => request<MyTagsResponse>(`${API_PREFIX}/tags/mine`, { auth: true }),
  suggest: (text: string) =>
    request<SuggestTagsResponse>(`${API_PREFIX}/tags/suggest`, { method: 'POST', body: { text } }),
}

/** Emotions */
export const emotionsApi = {
  mine: () => request<MyEmotionsResponse>(`${API_PREFIX}/emotions/mine`, { auth: true }),
}

/** Guided questions */
export const questionsApi = {
  guided: (input: GuidedQuestionsInput, language: string) =>
    request<GuidedQuestionsResponse>(
      `${API_PREFIX}/questions/guided?language=${encodeURIComponent(language)}`,
      { method: 'POST', auth: true, body: input },
    ),
}

/** Voice transcription */
export const asrApi = {
  transcribe: (fileUri: string, durationSec: number): Promise<TranscribeResult> => {
    const formData = new FormData()
    formData.append('file', {
      uri: fileUri,
      type: 'audio/m4a',
      name: 'recording.m4a',
    } as any)
    formData.append('duration_sec', String(durationSec))
    return request<TranscribeResult>(`${API_PREFIX}/asr/transcribe`, {
      method: 'POST', formData, auth: true,
    })
  },
}