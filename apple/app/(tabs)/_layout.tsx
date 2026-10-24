/**
 * Tab 导航（已登录主界面）
 * 底部使用悬浮毛玻璃导航栏（见 src/components/FloatingTabBar.tsx）
 */
import { Tabs } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import FloatingTabBar, { TAB_BAR_HEIGHT } from '@/components/FloatingTabBar'

export default function TabsLayout() {
  const { t } = useTranslation()
  const insets = useSafeAreaInsets()

  return (
    <Tabs
      tabBar={(props) => <FloatingTabBar {...props} />}
      screenOptions={{
        headerStyle: { backgroundColor: '#1a1a2e' },
        headerTintColor: '#e0e0ff',
        headerTitleStyle: { fontWeight: '600' },
        // 悬浮导航栏脱离布局流，用底部内边距给页面留出空间
        sceneStyle: {
          backgroundColor: '#1a1a2e',
          paddingBottom: TAB_BAR_HEIGHT + Math.max(insets.bottom, 10) + 18,
        },
      }}
    >
      <Tabs.Screen
        name="dreams"
        options={{
          title: t('dream.myDreams', '我的梦境'),
          tabBarLabel: t('dream.myDreams', '我的梦境'),
        }}
      />
      <Tabs.Screen
        name="community"
        options={{
          title: t('community.title', '社区'),
          tabBarLabel: t('community.title', '社区'),
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: t('profile.title', '我的'),
          tabBarLabel: t('profile.title', '我的'),
        }}
      />
      {/* 记录梦境页：保留路由但不在 tabBar 展示（由「我的梦境」页顶部按钮进入），
          保证所有设备底部始终只有 我的梦境 / 梦境社区 / 我的 三个 tab */}
      <Tabs.Screen
        name="record"
        options={{
          href: null,
          title: t('dream.record', '记录梦境'),
        }}
      />
    </Tabs>
  )
}
