/**
 * 梦境解读相关 API
 */
import { request, API_PREFIX, ApiError, API_BASE_URL, tokenStorage } from './client'
import type { Analysis, AnalysisFeedbackInput, AnalysisFeedbackOut } from '@/types'

export const analysisApi = {
  /** 发起解读 */
  request: (dreamId: string, language: string) =>
    request<Analysis>(
      `${API_PREFIX}/dreams/${encodeURIComponent(dreamId)}/analysis?language=${encodeURIComponent(language)}`,
      { method: 'POST', auth: true },
    ),

  /** 查询现行解读 */
  get: (dreamId: string) =>
    request<Analysis>(`${API_PREFIX}/dreams/${encodeURIComponent(dreamId)}/analysis`, { auth: true }),

  /** 重新生成 */
  regenerate: (dreamId: string, language: string) =>
    request<Analysis>(
      `${API_PREFIX}/dreams/${encodeURIComponent(dreamId)}/analysis/regenerate?language=${encodeURIComponent(language)}`,
      { method: 'POST', auth: true },
    ),

  /** 满意度反馈 */
  feedback: (analysisId: string, payload: AnalysisFeedbackInput) =>
    request<AnalysisFeedbackOut>(`${API_PREFIX}/analyses/${encodeURIComponent(analysisId)}/feedback`, {
      method: 'POST', body: payload, auth: true,
    }),
}

/** 追问流式事件（与后端 SSE `data:` 帧一一对应） */
export type FollowUpEvent =
  | { type: 'delta'; text: string }
  | { type: 'replace'; text: string }
  | { type: 'done'; message_id: string; round: number; safety_flag: string | null }
  | { type: 'error'; code: string }

export interface FollowUpStream {
  /** 中止流式请求（已收到的增量不受影响） */
  cancel: () => void
}

/** 解析单帧 SSE：取出所有 `data:` 行并 JSON 反序列化 */
function parseSseFrame(frame: string): FollowUpEvent | null {
  const data = frame
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trim())
    .join('\n')
  if (!data) return null
  try {
    return JSON.parse(data) as FollowUpEvent
  } catch {
    return null
  }
}

/**
 * 多轮追问 SSE 流式（POST /api/v1/analyses/{analysis_id}/messages）。
 *
 * React Native 的 fetch 不暴露响应体可读流，因此改用 XMLHttpRequest 的
 * onprogress 增量读取 responseText，再逐帧解析 `data: {json}`。
 * 服务端事件：delta（文本增量）/ replace（语言替换，需覆盖已推送内容）/
 * done（结束）/ error（网关耗尽，此时 HTTP 状态码仍为 200）。
 */
export async function streamFollowUp(
  analysisId: string,
  content: string,
  onEvent: (event: FollowUpEvent) => void,
  onError?: (error: unknown) => void,
): Promise<FollowUpStream> {
  const accessToken = await tokenStorage.getAccessToken()
  const xhr = new XMLHttpRequest()
  let consumed = 0
  let buffer = ''
  let settled = false

  const settle = (error?: unknown) => {
    if (settled) return
    settled = true
    if (error !== undefined) onError?.(error)
  }

  xhr.open(
    'POST',
    `${API_BASE_URL}${API_PREFIX}/analyses/${encodeURIComponent(analysisId)}/messages`,
  )
  xhr.setRequestHeader('Content-Type', 'application/json')
  xhr.setRequestHeader('Accept', 'text/event-stream')
  if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`)

  // 服务端逐帧下发，这里按 `\n\n` 切分，末尾不完整帧留到下一次
  xhr.onprogress = () => {
    buffer += xhr.responseText.slice(consumed)
    consumed = xhr.responseText.length
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      const event = parseSseFrame(frame)
      if (!event) continue
      onEvent(event)
      if (event.type === 'done' || event.type === 'error') settle()
    }
  }

  xhr.onload = () => {
    if (xhr.status >= 200 && xhr.status < 300) {
      settle()
      return
    }
    // 预检失败（409 解读未就绪 / 422 安全拦截 / 429 限流）以 JSON detail 返回
    let detail: unknown = xhr.responseText
    try { detail = JSON.parse(xhr.responseText) } catch {}
    settle(new ApiError(xhr.status, detail))
  }
  xhr.onerror = () => settle(new ApiError(xhr.status || 0, 'network_error'))
  xhr.ontimeout = () => settle(new ApiError(0, 'timeout'))

  xhr.send(JSON.stringify({ content }))

  return {
    cancel: () => {
      settled = true
      xhr.abort()
    },
  }
}