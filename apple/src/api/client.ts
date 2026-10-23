/**
 * API 客户端：统一请求封装，自动附带 Authorization 头；
 * 401 时单飞刷新 token 并重放原请求；
 * 刷新失败则清空会话并跳转登录页。
 */
import * as SecureStore from 'expo-secure-store'
import { API_BASE_URL as RAW_API_BASE_URL, API_PREFIX } from '@/constants/config'

export { API_PREFIX }

/**
 * 后端基础地址：统一去掉结尾的 `/`。
 * 若配置以 `/` 结尾（如 `http://host:8000/`），与以 `/` 开头的路径拼接会得到
 * `http://host:8000//api/v1/...`，后端会判定为未匹配路由并返回 404。
 */
export const API_BASE_URL = RAW_API_BASE_URL.replace(/\/+$/, '')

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

const TOKEN_KEYS = {
  access: 'dream_diary_access_token',
  refresh: 'dream_diary_refresh_token',
}

/** Token 存储（expo-secure-store） */
export const tokenStorage = {
  async getAccessToken(): Promise<string | null> {
    return SecureStore.getItemAsync(TOKEN_KEYS.access)
  },
  async getRefreshToken(): Promise<string | null> {
    return SecureStore.getItemAsync(TOKEN_KEYS.refresh)
  },
  async setTokens(access: string, refresh: string): Promise<void> {
    await Promise.all([
      SecureStore.setItemAsync(TOKEN_KEYS.access, access),
      SecureStore.setItemAsync(TOKEN_KEYS.refresh, refresh),
    ])
  },
  async clear(): Promise<void> {
    await Promise.all([
      SecureStore.deleteItemAsync(TOKEN_KEYS.access),
      SecureStore.deleteItemAsync(TOKEN_KEYS.refresh),
    ])
  },
}

interface RequestOptions {
  method?: string
  body?: unknown
  auth?: boolean
  formData?: FormData
  retryOn401?: boolean
}

/** 模块级单飞刷新 Promise */
let refreshPromise: Promise<boolean> | null = null

async function doRefresh(): Promise<boolean> {
  const refreshToken = await tokenStorage.getRefreshToken()
  if (!refreshToken) return false

  try {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
    if (!res.ok) {
      await tokenStorage.clear()
      return false
    }
    const tokens = await res.json()
    await tokenStorage.setTokens(tokens.access_token, tokens.refresh_token)
    return true
  } catch {
    return false
  }
}

async function refreshOnce(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = doRefresh()
      .catch(() => false)
      .finally(() => { refreshPromise = null })
  }
  return refreshPromise
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, auth = false, formData, retryOn401 = true } = options

  const headers: Record<string, string> = {}
  if (!formData && body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  if (auth) {
    const accessToken = await tokenStorage.getAccessToken()
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    body: formData ?? (body !== undefined ? JSON.stringify(body) : undefined),
  })

  // 401：尝试单飞刷新后重放
  if (res.status === 401 && auth && retryOn401) {
    if (await refreshOnce()) {
      return request<T>(path, { ...options, retryOn401: false })
    }
    throw new ApiError(401, 'session_expired')
  }

  if (res.status === 204) {
    return undefined as T
  }

  const text = await res.text()
  let data: unknown = null
  if (text) {
    try { data = JSON.parse(text) } catch { data = text }
  }

  if (!res.ok) {
    const detail =
      data !== null && typeof data === 'object' && 'detail' in (data as Record<string, unknown>)
        ? (data as Record<string, unknown>).detail
        : data
    throw new ApiError(res.status, detail)
  }

  return data as T
}

// ==================== Auth API ====================

import type { RegisterPayload, RegisterResult, TokenPair, User } from '@/types'

export const authApi = {
  register: (payload: RegisterPayload) =>
    request<RegisterResult>(`${API_PREFIX}/auth/register`, { method: 'POST', body: payload }),

  /** 登录：后端为 OAuth2 密码模式，必须提交 x-www-form-urlencoded 表单 */
  login: async (email: string, password: string): Promise<TokenPair> => {
    const formBody = new URLSearchParams({ username: email, password }).toString()
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: formBody,
    })
    const text = await res.text()
    const data = text ? JSON.parse(text) : null
    if (!res.ok) {
      const detail = data && typeof data === 'object' && 'detail' in data ? data.detail : data
      throw new ApiError(res.status, detail)
    }
    return data as TokenPair
  },

  logout: async (): Promise<void> => {
    const refreshToken = await tokenStorage.getRefreshToken()
    if (!refreshToken) return
    await request<void>(`${API_PREFIX}/auth/logout`, {
      method: 'POST', auth: true, body: { refresh_token: refreshToken },
    }).catch(() => {}) // 忽略网络错误
    await tokenStorage.clear()
  },

  me: () => request<User>(`${API_PREFIX}/auth/me`, { auth: true }),
}