/**
 * 认证状态管理（Zustand）
 */
import { create } from 'zustand'
import { authApi, tokenStorage } from '@/api/client'
import type { User } from '@/types'

interface AuthState {
  user: User | null
  isLoading: boolean
  isAuthenticated: boolean

  /** 尝试从 SecureStore 恢复会话 */
  restoreSession: () => Promise<void>

  /** 登录：返回成功与否 */
  login: (email: string, password: string) => Promise<boolean>

  /** 注册：返回成功与否（dev 下 auto-verify=true 时自动登录） */
  register: (payload: Parameters<typeof authApi.register>[0]) => Promise<{ success: boolean; needVerify?: boolean }>

  /** 登出 */
  logout: () => Promise<void>

  /** 刷新用户信息 */
  refreshUser: () => Promise<void>

  /** 直接写入用户信息（如更新昵称后同步） */
  setUser: (user: User) => void
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  isLoading: true,
  isAuthenticated: false,

  restoreSession: async () => {
    try {
      const accessToken = await tokenStorage.getAccessToken()
      if (!accessToken) {
        set({ isLoading: false, isAuthenticated: false, user: null })
        return
      }
      const user = await authApi.me()
      set({ user, isAuthenticated: true, isLoading: false })
    } catch {
      await tokenStorage.clear()
      set({ user: null, isAuthenticated: false, isLoading: false })
    }
  },

  login: async (email, password) => {
    try {
      const tokens = await authApi.login(email, password)
      await tokenStorage.setTokens(tokens.access_token, tokens.refresh_token)
      const user = await authApi.me()
      set({ user, isAuthenticated: true })
      return true
    } catch {
      return false
    }
  },

  register: async (payload) => {
    try {
      const result = await authApi.register(payload)
      // dev auto-verify 模式：响应直接附带 token 对
      if (result.access_token && result.refresh_token) {
        await tokenStorage.setTokens(result.access_token, result.refresh_token)
        const user = await authApi.me()
        set({ user, isAuthenticated: true })
        return { success: true }
      }
      // 生产模式：需要邮箱验证
      return { success: true, needVerify: true }
    } catch {
      return { success: false }
    }
  },

  logout: async () => {
    await authApi.logout()
    set({ user: null, isAuthenticated: false })
  },

  refreshUser: async () => {
    try {
      const user = await authApi.me()
      set({ user })
    } catch {
      // 静默失败
    }
  },

  setUser: (user) => set({ user }),
}))