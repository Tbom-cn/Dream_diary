/**
 * 首页 / 欢迎页（App 启动后的第一屏，未登录时展示）
 * 路由为 /（根路由）
 *
 * 说明：expo-router 中「组目录」不占用 URL，所以 `(auth)/index.tsx` 与
 * `(tabs)/index.tsx` 都会映射到 `/`。为了让 `/` 是首页，「我的梦境」已移至
 * `(tabs)/dreams.tsx`（路由 `/dreams`）。
 */
import { View, Text, TouchableOpacity, StyleSheet, ScrollView } from 'react-native'
import { router, Redirect } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/stores/auth'

const FEATURES = [
  { icon: '✍️', titleKey: 'home.feature1Title', descKey: 'home.feature1Desc', titleFb: '随口记录', descFb: '文字或语音，一分钟记下醒来时的片段' },
  { icon: '🌗', titleKey: 'home.feature2Title', descKey: 'home.feature2Desc', titleFb: '情绪解读', descFb: '识别梦境情绪，沉淀成属于你的情绪档案' },
  { icon: '🔒', titleKey: 'home.feature3Title', descKey: 'home.feature3Desc', titleFb: '私密可控', descFb: '默认仅自己可见，想分享时再选择公开' },
] as const

export default function WelcomeScreen() {
  const { t } = useTranslation()
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)

  // 已登录时不停留在首页，直接进主界面
  if (isAuthenticated) {
    return <Redirect href="/dreams" />
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <View style={styles.hero}>
        <Text style={styles.moon}>🌙</Text>
        <Text style={styles.appName}>{t('app.name', 'Dream Diary')}</Text>
        <Text style={styles.tagline}>{t('app.tagline', '记录梦境，解读内心')}</Text>
        <Text style={styles.subtitle}>
          {t('home.subtitle', '把每晚的梦记下来，慢慢看懂自己')}
        </Text>
      </View>

      <View style={styles.features}>
        {FEATURES.map((f) => (
          <View key={f.titleKey} style={styles.featureCard}>
            <Text style={styles.featureIcon}>{f.icon}</Text>
            <View style={styles.featureTextWrap}>
              <Text style={styles.featureTitle}>{t(f.titleKey, f.titleFb)}</Text>
              <Text style={styles.featureDesc}>{t(f.descKey, f.descFb)}</Text>
            </View>
          </View>
        ))}
      </View>

      <View style={styles.actions}>
        <TouchableOpacity
          style={styles.primaryButton}
          onPress={() => router.push('/login')}
        >
          <Text style={styles.primaryText}>{t('home.getStarted', '开始使用')}</Text>
        </TouchableOpacity>

        <View style={styles.footer}>
          <Text style={styles.footerText}>{t('auth.noAccount', '还没有账号？')}</Text>
          <TouchableOpacity onPress={() => router.push('/register')}>
            <Text style={styles.link}>{t('auth.goRegister', '立即注册')}</Text>
          </TouchableOpacity>
        </View>
      </View>
    </ScrollView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  content: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 32, paddingVertical: 48 },
  hero: { alignItems: 'center', marginBottom: 40 },
  moon: { fontSize: 64, marginBottom: 12 },
  appName: { fontSize: 32, fontWeight: '700', color: '#e0e0ff', marginBottom: 8 },
  tagline: { fontSize: 15, color: '#8B5CF6', fontWeight: '600', marginBottom: 12 },
  subtitle: { fontSize: 14, color: '#a0a0c0', textAlign: 'center', lineHeight: 22 },
  features: { gap: 12, marginBottom: 40 },
  featureCard: {
    flexDirection: 'row', alignItems: 'center', gap: 14,
    backgroundColor: '#16213e', borderRadius: 14, padding: 14,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  featureIcon: { fontSize: 24 },
  featureTextWrap: { flex: 1 },
  featureTitle: { fontSize: 15, fontWeight: '600', color: '#e0e0ff', marginBottom: 4 },
  featureDesc: { fontSize: 13, color: '#6b6b8b', lineHeight: 19 },
  actions: { gap: 16 },
  primaryButton: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16, alignItems: 'center',
  },
  primaryText: { color: '#fff', fontSize: 16, fontWeight: '600' },
  footer: { flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 4 },
  footerText: { color: '#6b6b8b', fontSize: 14 },
  link: { color: '#8B5CF6', fontSize: 14, fontWeight: '600' },
})
