/**
 * 通知服务：本地提醒（定期 / 不定期）+ 远程推送 token 注册。
 *
 * - 本地提醒不依赖后端，用户开启后即可收到「记录梦境」提醒；
 * - 远程推送通过 Expo Push Service：把设备的 Expo push token 上报给后端，
 *   后端在解读完成等场景调用 /api/v1/devices/push-token 对应的推送服务下发。
 *
 * 注意：本模块在导入时即注册前台通知处理器，需在应用入口（app/_layout.tsx）导入一次。
 */
import { Platform } from 'react-native'
import * as Notifications from 'expo-notifications'
import * as Device from 'expo-device'
import Constants from 'expo-constants'
import i18n from '@/i18n'
import { devicesApi } from '@/api/devices'
import type { NotificationPrefs } from '@/stores/settings'

/** 定期提醒的通知标识（固定 id，便于重复调度时覆盖） */
const DAILY_IDENTIFIER = 'dream-diary-daily'
/** 不定期（随机）提醒的通知标识前缀 */
const OCCASIONAL_PREFIX = 'dream-diary-occasional-'
/** 不定期提醒预排条数（iOS 待发通知上限 64，保守取值并留出余量） */
const OCCASIONAL_COUNT = 8
/** 不定期提醒预排时间跨度（天） */
const OCCASIONAL_HORIZON_DAYS = 14
/** Android 通知渠道 id */
const CHANNEL_ID = 'dream-reminders'

/** 前台收到通知时的展示行为 */
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowAlert: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
})

/** 是否已同步过本地提醒（避免每次进入前台重复重建） */
let localRemindersSynced = false

/** Android 需要显式创建通知渠道，否则通知不会展示 */
export async function ensureAndroidChannel(): Promise<void> {
  if (Platform.OS !== 'android') return
  await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
    name: i18n.t('notifications.title', '消息通知'),
    importance: Notifications.AndroidImportance.DEFAULT,
    sound: 'default',
  })
}

/** 申请通知权限（已授权直接返回 true；被永久拒绝返回 false） */
export async function ensureNotificationPermission(): Promise<boolean> {
  const current = await Notifications.getPermissionsAsync()
  if (current.granted) return true
  if (!current.canAskAgain) return false
  const requested = await Notifications.requestPermissionsAsync()
  return requested.granted
}

/** 是否已获得通知权限（不弹窗） */
export async function hasNotificationPermission(): Promise<boolean> {
  const current = await Notifications.getPermissionsAsync()
  return current.granted
}

/** 清空全部本地提醒 */
export async function cancelAllReminders(): Promise<void> {
  await Notifications.cancelAllScheduledNotificationsAsync()
  localRemindersSynced = false
}

function reminderContent() {
  return {
    title: i18n.t('notifications.reminderTitle', '记录今天的梦境'),
    body: i18n.t('notifications.reminderBody', '花几分钟写下昨晚的梦，AI 帮你解读。'),
    sound: 'default' as const,
    data: { route: '/(tabs)/record' },
  }
}

/**
 * 依据偏好重建全部本地提醒。
 * 关闭总开关时会清空已有提醒；开启时按「定期 + 不定期」分别调度。
 */
export async function syncLocalReminders(prefs: NotificationPrefs): Promise<void> {
  await cancelAllReminders()
  if (!prefs.enabled) return

  await ensureAndroidChannel()

  if (prefs.dailyEnabled) {
    await Notifications.scheduleNotificationAsync({
      identifier: DAILY_IDENTIFIER,
      content: reminderContent(),
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DAILY,
        hour: prefs.dailyHour,
        minute: prefs.dailyMinute,
        channelId: CHANNEL_ID,
      },
    })
  }

  if (prefs.occasionalEnabled) {
    const now = Date.now()
    const horizonMs = OCCASIONAL_HORIZON_DAYS * 24 * 60 * 60 * 1000
    for (let i = 0; i < OCCASIONAL_COUNT; i += 1) {
      // 在未来 1 小时 ~ 14 天内随机取一个时刻
      const offsetMs = 60 * 60 * 1000 + Math.floor(Math.random() * (horizonMs - 60 * 60 * 1000))
      await Notifications.scheduleNotificationAsync({
        identifier: `${OCCASIONAL_PREFIX}${i}`,
        content: reminderContent(),
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.DATE,
          date: new Date(now + offsetMs),
          channelId: CHANNEL_ID,
        },
      })
    }
  }

  localRemindersSynced = true
}

/** 取出通知点击后应跳转的路由（无则返回 null） */
export function routeFromNotificationResponse(
  response: Notifications.NotificationResponse,
): string | null {
  const route = response.notification.request.content.data?.route
  return typeof route === 'string' && route.length > 0 ? route : null
}

// ==================== 远程推送 ====================

/** 本设备已注册的 Expo push token（用于登出时注销） */
let registeredPushToken: string | null = null

/** 读取当前设备的 Expo push token（模拟器 / 未授权 / 取号失败均返回 null） */
export async function getPushToken(): Promise<string | null> {
  if (!Device.isDevice) return null
  if (!(await ensureNotificationPermission())) return null

  const projectId =
    Constants?.expoConfig?.extra?.eas?.projectId ?? Constants?.easConfig?.projectId ?? undefined

  try {
    const { data } = await Notifications.getExpoPushTokenAsync(
      projectId ? { projectId } : undefined,
    )
    return data
  } catch {
    // 无网络 / 未配置推送凭据：静默降级，不影响本地提醒
    return null
  }
}

/**
 * 获取并向后端注册本设备的推送 token（登录后调用）。
 * 失败时静默返回 null——本地提醒仍然可用。
 */
export async function registerPushToken(): Promise<string | null> {
  const token = await getPushToken()
  if (!token) return null

  try {
    await devicesApi.registerPushToken({
      token,
      platform: Platform.OS === 'ios' ? 'ios' : 'android',
      device_id: null,
      app_version: Constants?.expoConfig?.version ?? null,
    })
    registeredPushToken = token
    return token
  } catch {
    return null
  }
}

/** 注销本设备推送 token（登出时调用；失败静默） */
export async function unregisterPushToken(): Promise<void> {
  const token = registeredPushToken ?? (await getPushToken())
  registeredPushToken = null
  if (!token) return
  try {
    await devicesApi.unregisterPushToken(token)
  } catch {
    // 忽略：登出流程不应被网络错误阻断
  }
}

/** 本地提醒是否已同步 */
export function isLocalRemindersSynced(): boolean {
  return localRemindersSynced
}
