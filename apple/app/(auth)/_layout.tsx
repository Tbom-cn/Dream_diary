/**
 * Auth 栈导航（未登录）
 */
import { Stack } from 'expo-router'

export default function AuthLayout() {
  return (
    <Stack screenOptions={{
      headerStyle: { backgroundColor: '#1a1a2e' },
      headerTintColor: '#e0e0ff',
      headerTitleStyle: { fontWeight: '600' },
      contentStyle: { backgroundColor: '#1a1a2e' },
    }}>
      {/* 首页 / 欢迎页：全屏无导航栏 */}
      <Stack.Screen name="index" options={{ headerShown: false }} />
      <Stack.Screen name="login" options={{ title: '登录' }} />
      <Stack.Screen name="register" options={{ title: '注册' }} />
    </Stack>
  )
}