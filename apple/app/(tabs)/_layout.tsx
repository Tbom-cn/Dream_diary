/**
 * Tab 导航（已登录主界面）
 */
import { Tabs } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { Text } from 'react-native'

function TabIcon({ label, focused }: { label: string; focused: boolean }) {
  const icons: Record<string, string> = {
    dreams: '🛏️',
    record: '✏️',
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
        name="record"
        options={{
          title: t('dream.record', '记录梦境'),
          tabBarLabel: t('dream.record', '记录'),
          tabBarIcon: ({ focused }) => <TabIcon label="record" focused={focused} />,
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
    </Tabs>
  )
}