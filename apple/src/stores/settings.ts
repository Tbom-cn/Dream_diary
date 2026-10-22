/**
 * 本地设置状态（Zustand + expo-secure-store 持久化）。
 * 目前承载「消息通知」相关偏好：定期（每日定时）与不定期（随机时段）提醒。
 */
import { create } from 'zustand'
import * as SecureStore from 'expo-secure-store'

const SETTINGS_KEY = 'dream_diary_settings'

export interface NotificationPrefs {
  /** 通知总开关 */
  enabled: boolean
  /** 定期：每日固定时刻提醒 */
  dailyEnabled: boolean
  dailyHour: number
  dailyMinute: number
  /** 不定期：随机时段推送提醒 */
  occasionalEnabled: boolean
}

export const DEFAULT_NOTIFICATION_PREFS: NotificationPrefs = {
  enabled: false,
  dailyEnabled: true,
  dailyHour: 21,
  dailyMinute: 30,
  occasionalEnabled: true,
}

interface SettingsState {
  notification: NotificationPrefs
  /** 是否已从持久化存储读取完成 */
  hydrated: boolean
  /** 从 SecureStore 读取设置 */
  hydrate: () => Promise<void>
  /** 更新通知偏好并落盘 */
  setNotificationPrefs: (patch: Partial<NotificationPrefs>) => Promise<void>
}

async function persist(prefs: NotificationPrefs): Promise<void> {
  await SecureStore.setItemAsync(SETTINGS_KEY, JSON.stringify({ notification: prefs }))
}

export const useSettingsStore = create<SettingsState>((set, get) => ({
  notification: DEFAULT_NOTIFICATION_PREFS,
  hydrated: false,

  hydrate: async () => {
    try {
      const raw = await SecureStore.getItemAsync(SETTINGS_KEY)
      const parsed = raw ? JSON.parse(raw) : null
      const prefs = parsed?.notification
      set({
        notification: prefs ? { ...DEFAULT_NOTIFICATION_PREFS, ...prefs } : DEFAULT_NOTIFICATION_PREFS,
        hydrated: true,
      })
    } catch {
      set({ notification: DEFAULT_NOTIFICATION_PREFS, hydrated: true })
    }
  },

  setNotificationPrefs: async (patch) => {
    const next = { ...get().notification, ...patch }
    set({ notification: next })
    await persist(next)
  },
}))
