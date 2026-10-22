/**
 * 根布局：
 * - 初始化 i18n 与本地设置；
 * - 恢复登录会话，登录后注册推送 token、登出时注销；
 * - 根据通知偏好在本地重建「定期 / 不定期」提醒；
 * - 点击通知时跳转到记录梦境页。
 */
import { useEffect } from 'react'
import { Stack, router } from 'expo-router'
import type { Href } from 'expo-router'
import { ActivityIndicator, View } from 'react-native'
import * as Notifications from 'expo-notifications'
import '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import {
  registerPushToken,
  unregisterPushToken,
  syncLocalReminders,
  routeFromNotificationResponse,
} from '@/services/notifications'

export default function RootLayout() {
  const { isLoading, isAuthenticated, restoreSession } = useAuthStore()
  const { notification, hydrated, hydrate } = useSettingsStore()
  const lastNotificationResponse = Notifications.useLastNotificationResponse()

  useEffect(() => {
    restoreSession()
    hydrate()
  }, [])

  // 登录后向服务端注册本设备推送 token；登出时注销
  useEffect(() => {
    if (isLoading) return
    if (isAuthenticated) {
      registerPushToken()
    } else {
      unregisterPushToken()
    }
  }, [isLoading, isAuthenticated])

  // 设置就绪 / 变更后，按偏好重建本地提醒
  useEffect(() => {
    if (!hydrated) return
    syncLocalReminders(notification).catch(() => {})
  }, [hydrated, notification])

  // 点击通知横幅时按 data.route 跳转
  useEffect(() => {
    if (!lastNotificationResponse) return
    const route = routeFromNotificationResponse(lastNotificationResponse)
    if (route) router.push(route as Href)
  }, [lastNotificationResponse])

  if (isLoading) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' }}>
        <ActivityIndicator size="large" color="#8B5CF6" />
      </View>
    )
  }

  return (
    <Stack screenOptions={{ headerShown: false }}>
      {isAuthenticated ? (
        <Stack.Screen name="(tabs)" />
      ) : (
        <Stack.Screen name="(auth)" />
      )}
    </Stack>
  )
}
