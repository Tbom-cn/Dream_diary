/**
 * Tab 导航（已登录主界面）
 */
import { Tabs } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { Text } from 'react-native'

function TabIcon({ label, focused }: { label: string; focused: boolean }) {
  const icons: Record<string, string> = {
    dreams: '🛏️',
    community: '🌐',
    profile: '👤',
  }
  return (
    <Text style={{ fontSize: focused ? 24 : 20, opacity: focused ? 1 : 0.6 }}>
      {icons[label] ?? '●'}
    </Text>
  )
}

export default function TabsLayout() {
  const { t } = useTranslation()

  return (
    <Tabs screenOptions={{
      headerStyle: { backgroundColor: '#1a1a2e' },
      headerTintColor: '#e0e0ff',
      headerTitleStyle: { fontWeight: '600' },
      tabBarStyle: {
        backgroundColor: '#16213e',
        borderTopColor: '#2a2a4a',
        borderTopWidth: 0.5,
      },
      tabBarActiveTintColor: '#8B5CF6',
      tabBarInactiveTintColor: '#6b6b8b',
      tabBarLabelStyle: { fontSize: 11, fontWeight: '500' },
    }}>
      <Tabs.Screen
        name="dreams"
        options={{
          title: t('dream.myDreams', '我的梦境'),
          tabBarLabel: t('dream.myDreams', '我的梦境'),
          tabBarIcon: ({ focused }) => <TabIcon label="dreams" focused={focused} />,
        }}
      />
      <Tabs.Screen
        name="community"
        options={{
          title: t('community.title', '社区'),
          tabBarLabel: t('community.title', '社区'),
          tabBarIcon: ({ focused }) => <TabIcon label="community" focused={focused} />,
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: t('profile.title', '我的'),
          tabBarLabel: t('profile.title', '我的'),
          tabBarIcon: ({ focused }) => <TabIcon label="profile" focused={focused} />,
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