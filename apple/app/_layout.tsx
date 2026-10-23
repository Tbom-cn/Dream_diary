/**
 * 根布局：
 * - 初始化 i18n 与本地设置；
 * - 恢复登录会话，登录后注册推送 token、登出时注销；
 * - 根据通知偏好在本地重建「定期 / 不定期」提醒；
 * - 点击通知时跳转到记录梦境页。
 */
import { useEffect } from 'react'
import { Stack, router, useSegments } from 'expo-router'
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
  const segments = useSegments()

  useEffect(() => {
    restoreSession()
    hydrate()
  }, [])

  // 登录门禁：未登录时只允许停留在 (auth) 分组（首页 / 登录 / 注册），
  // 一旦进到主界面就送回首页；已登录时把用户从登录 / 注册页送回主界面
  // （首页自身会用 <Redirect> 处理「已登录却停在首页」的情况）。
  // 注意：expo-router 会把文件系统里发现的所有路由都注册进 Stack（在布局里条件渲染
  // <Stack.Screen> 只会影响顺序，不会移除其它路由），因此必须在代码里用跳转来拦截。
  useEffect(() => {
    if (isLoading) return
    const inAuthGroup = segments[0] === '(auth)'
    if (!isAuthenticated && !inAuthGroup) {
      router.replace('/')
      return
    }
    if (isAuthenticated && inAuthGroup && segments.length > 1) {
      router.replace('/dreams')
    }
  }, [isLoading, isAuthenticated, segments])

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
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="(auth)" />
    </Stack>
  )
}
