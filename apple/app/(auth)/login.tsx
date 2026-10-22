/**
 * 登录页面
 */
import { useState } from 'react'
import { View, Text, TextInput, TouchableOpacity, StyleSheet, Alert, KeyboardAvoidingView, Platform, ScrollView } from 'react-native'
import { router, Link } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/stores/auth'

export default function LoginScreen() {
  const { t } = useTranslation()
  const login = useAuthStore((s) => s.login)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)

  const handleLogin = async () => {
    if (!email.trim() || !password.trim()) {
      Alert.alert('', '请输入邮箱和密码')
      return
    }
    setLoading(true)
    const success = await login(email.trim(), password)
    setLoading(false)
    if (!success) {
      Alert.alert(t('common.error', '出错了'), '登录失败，请检查邮箱和密码')
    }
    // 登录成功后 useAuthStore 状态自动更新，root layout 会自动切换到 tabs
  }

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
        <View style={styles.header}>
          <Text style={styles.appName}>{t('app.name', 'Dream Diary')}</Text>
          <Text style={styles.tagline}>{t('app.tagline', '记录梦境，解读内心')}</Text>
        </View>

        <View style={styles.form}>
          <TextInput
            style={styles.input}
            placeholder={t('auth.email', '邮箱')}
            placeholderTextColor="#6b6b8b"
            keyboardType="email-address"
            autoCapitalize="none"
            autoCorrect={false}
            value={email}
            onChangeText={setEmail}
          />
          <TextInput
            style={styles.input}
            placeholder={t('auth.password', '密码')}
            placeholderTextColor="#6b6b8b"
            secureTextEntry
            value={password}
            onChangeText={setPassword}
          />

          <TouchableOpacity
            style={[styles.button, loading && styles.buttonDisabled]}
            onPress={handleLogin}
            disabled={loading}
          >
            <Text style={styles.buttonText}>
              {loading ? t('common.loading', '...') : t('auth.loginButton', '登录')}
            </Text>
          </TouchableOpacity>

          <View style={styles.footer}>
            <Text style={styles.footerText}>{t('auth.noAccount', '还没有账号？')}</Text>
            <Link href="/register" style={styles.link}>
              {t('auth.goRegister', '立即注册')}
            </Link>
          </View>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  scroll: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 32 },
  header: { alignItems: 'center', marginBottom: 48 },
  appName: { fontSize: 32, fontWeight: '700', color: '#e0e0ff', marginBottom: 8 },
  tagline: { fontSize: 14, color: '#8B5CF6' },
  form: { gap: 16 },
  input: {
    backgroundColor: '#16213e', borderRadius: 12, paddingHorizontal: 16, paddingVertical: 14,
    fontSize: 16, color: '#e0e0ff', borderWidth: 1, borderColor: '#2a2a4a',
  },
  button: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16,
    alignItems: 'center', marginTop: 8,
  },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: '#fff', fontSize: 16, fontWeight: '600' },
  footer: { flexDirection: 'row', justifyContent: 'center', marginTop: 24, gap: 4 },
  footerText: { color: '#6b6b8b', fontSize: 14 },
  link: { color: '#8B5CF6', fontSize: 14, fontWeight: '600' },
})