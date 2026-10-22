/**
 * 客户端埋点 SDK：
 * - 内存队列 + 定时批量上报（5 秒或 10 条阈值，先到者触发；服务端单批上限 50 条）；
 * - pagehide 时用 navigator.sendBeacon 兜底（页面卸载阶段 fetch 不可靠）；
 * - anonymous_id 持久化在 localStorage（首次用 crypto.randomUUID 生成）；
 * - 请求体字段名对齐 backend/app/schemas/events.py 的 EventIn。
 */
import type { TrackEvent } from '@/types'

const BATCH_ENDPOINT = '/api/v1/events/batch'
const FLUSH_INTERVAL_MS = 5000
const BATCH_SIZE_LIMIT = 10
const CLIENT_ID_STORAGE_KEY = 'dd_client_id'

/** 生成 v4 格式 UUID（兼容无 crypto.randomUUID 的极旧环境） */
function randomUuid(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

/** 读取或首次生成持久化的匿名客户端标识（必须为合法 UUID，服务端按 uuid.UUID 解析） */
function getClientId(): string {
  try {
    const existing = window.localStorage.getItem(CLIENT_ID_STORAGE_KEY)
    if (existing) return existing

    const id = randomUuid()
    window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, id)
    return id
  } catch {
    // localStorage 不可用（如隐私模式）时退化为会话内随机 UUID（不持久化）
    return randomUuid()
  }
}

const clientId = getClientId()

/** 内存事件队列 */
let queue: TrackEvent[] = []
let timer: ReturnType<typeof setTimeout> | null = null

/**
 * 实际上报。beacon=false 时走 fetch（keepalive 保证页面卸载前发出）；
 * 埋点失败不影响业务，静默忽略。
 */
function flush(useBeacon = false): void {
  if (queue.length === 0) return

  const events = queue
  queue = []
  if (timer) {
    clearTimeout(timer)
    timer = null
  }

  const body = JSON.stringify({ events })

  try {
    if (useBeacon && typeof navigator.sendBeacon === 'function') {
      const blob = new Blob([body], { type: 'application/json' })
      if (navigator.sendBeacon(BATCH_ENDPOINT, blob)) return
      // sendBeacon 入队失败时降级为 fetch
    }
    void fetch(BATCH_ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {
      /* 埋点失败静默 */
    })
  } catch {
    /* 埋点失败静默 */
  }
}

/** 到达时间阈值后触发批量上报 */
function scheduleFlush(): void {
  if (timer) return
  timer = setTimeout(() => {
    timer = null
    flush()
  }, FLUSH_INTERVAL_MS)
}

/** 记录一条埋点事件（业务侧唯一入口） */
export function track(name: string, props?: Record<string, unknown>): void {
  const event: TrackEvent = {
    event: name,
    occurred_at: new Date().toISOString(),
    props,
    anonymous_id: clientId,
  }
  queue.push(event)
  if (queue.length >= BATCH_SIZE_LIMIT) {
    flush()
  } else {
    scheduleFlush()
  }
}

// 页面卸载兜底：清定时器并改用 sendBeacon 同步发出
window.addEventListener('pagehide', () => {
  flush(true)
})
