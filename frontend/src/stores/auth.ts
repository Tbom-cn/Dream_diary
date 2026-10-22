/**
 * 认证状态：zustand + localStorage 持久化。
 * 保存 token 对与当前用户，供 API 层与路由守卫读取。
 */
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { TokenPair, User } from '@/types'

interface AuthState {
  accessToken: string | null
  refreshToken: string | null
  user: User | null
  /** 登录/刷新成功后写入会话；user 可选（登录后单独拉取 /me） */
  setSession: (tokens: TokenPair, user?: User | null) => void
  setUser: (user: User) => void
  clear: () => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      setSession: (tokens, user = null) =>
        set({
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          user: user ?? null,
        }),
      setUser: (user) => set({ user }),
      clear: () => set({ accessToken: null, refreshToken: null, user: null }),
    }),
    { name: 'dream-diary-auth' },
  ),
)
