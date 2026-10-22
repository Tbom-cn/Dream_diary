/**
 * 主题状态：zustand + localStorage 持久化。
 * 目前支持 "warm"（暖金，默认）与 "cool"（冷紫，经典）。
 * 新增主题只需在 index.css 追加 [data-theme="xxx"] 块并在 THEME_ORDER 中注册，
 * 名称文案在 i18n 资源（nav.themes.*）中补充。
 */
import { create } from 'zustand'
import { persist } from 'zustand/middleware'

/** 可用的主题类型 */
export type ThemeId = 'warm' | 'cool'

export const THEME_ORDER: ThemeId[] = ['warm', 'cool'] as const

const DEFAULT_THEME: ThemeId = 'warm'
const STORAGE_KEY = 'dream-diary-theme'

/**
 * 应用 data-theme 属性到 <html>（不依赖 React 生命周期，Component 挂载前即可生效）。
 * 初始化时由 main.tsx 调用；切换时由 ThemeSwitcher 调用。
 */
export function applyTheme(theme: ThemeId): void {
  document.documentElement.setAttribute('data-theme', theme)
}

/** 读取持久化主题；首次访问或存储不可用时返回默认暖金 */
export function resolveInitialTheme(): ThemeId {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    // zustand persist 存储为 JSON 字符串包装的 { state: { theme: "warm" } } 结构
    if (saved) {
      const parsed = JSON.parse(saved) as { state?: { theme?: string } }
      const theme = parsed?.state?.theme
      if (theme === 'warm' || theme === 'cool') return theme as ThemeId
    }
  } catch {
    /* localStorage 不可用时回退默认 */
  }
  return DEFAULT_THEME
}

interface ThemeState {
  theme: ThemeId
  setTheme: (theme: ThemeId) => void
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      theme: DEFAULT_THEME,
      setTheme: (theme) => {
        applyTheme(theme)
        set({ theme })
      },
    }),
    { name: STORAGE_KEY },
  ),
)