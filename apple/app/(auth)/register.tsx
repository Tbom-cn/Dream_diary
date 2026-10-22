/**
 * 注册页面
 */
import { useState } from 'react'
import { View, Text, TextInput, TouchableOpacity, StyleSheet, Alert, KeyboardAvoidingView, Platform, ScrollView, Switch } from 'react-native'
import { router, Link } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/stores/auth'
import type { RegisterPayload } from '@/types'

export default function RegisterScreen() {
  const { t } = useTranslation()
  const register = useAuthStore((s) => s.register)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [birthYear, setBirthYear] = useState('')
  const [agreedTerms, setAgreedTerms] = useState(false)
  const [agreedAge, setAgreedAge] = useState(false)
  const [loading, setLoading] = useState(false)

  const handleRegister = async () => {
    if (!email.trim() || !password.trim()) {
      Alert.alert('', '请输入邮箱和密码')
      return
    }
    if (password.length < 8) {
      Alert.alert('', '密码至少需要 8 个字符')
      return
    }
    if (!birthYear.trim() || isNaN(Number(birthYear))) {
      Alert.alert('', '请输入有效的出生年份')
      return
    }
    if (!agreedTerms || !agreedAge) {
      Alert.alert('', '请同意用户协议和年龄声明')
      return
    }

    const payload: RegisterPayload = {
      email: email.trim(),
      password,
      birth_year: Number(birthYear),
      country: 'CN',
      timezone: 'Asia/Shanghai',
      consents: {
        terms_of_service: agreedTerms,
        privacy_policy: agreedTerms,
        age_declaration: agreedAge,
      },
    }

    setLoading(true)
    const result = await register(payload)
    setLoading(false)

    if (result.success) {
      if (result.needVerify) {
        Alert.alert(t('auth.verifyEmail', '验证邮箱'), t('auth.verifyEmailHint', '验证邮件已发送', { email }), [
          { text: t('common.ok', '确定'), onPress: () => router.replace('/login') },
        ])
      }
      // auto-verify 模式：自动登录，不需要额外操作
    } else {
      Alert.alert(t('common.error', '出错了'), '注册失败，请稍后重试')
    }
  }

  return (
    <KeyboardAvoidingView
      style={styles.container}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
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
          <TextInput
            style={styles.input}
            placeholder={t('auth.birthYear', '出生年份')}
            placeholderTextColor="#6b6b8b"
            keyboardType="number-pad"
            maxLength={4}
            value={birthYear}
            onChangeText={setBirthYear}
          />

          <View style={styles.checkRow}>
            <Switch
              value={agreedTerms}
              onValueChange={setAgreedTerms}
              trackColor={{ false: '#2a2a4a', true: '#8B5CF680' }}
              thumbColor={agreedTerms ? '#8B5CF6' : '#6b6b8b'}
            />
            <Text style={styles.checkLabel}>
              {t('auth.agreeTerms', '我已阅读并同意')}{' '}
              <Text style={styles.link}>{t('auth.termsOfService', '用户协议')}</Text>{' & '}
              <Text style={styles.link}>{t('auth.privacyPolicy', '隐私政策')}</Text>
            </Text>
          </View>

          <View style={styles.checkRow}>
            <Switch
              value={agreedAge}
              onValueChange={setAgreedAge}
              trackColor={{ false: '#2a2a4a', true: '#8B5CF680' }}
              thumbColor={agreedAge ? '#8B5CF6' : '#6b6b8b'}
            />
            <Text style={styles.checkLabel}>{t('auth.ageDeclaration', '我年满 18 岁')}</Text>
          </View>

          <TouchableOpacity
            style={[styles.button, loading && styles.buttonDisabled]}
            onPress={handleRegister}
            disabled={loading}
          >
            <Text style={styles.buttonText}>
              {loading ? t('common.loading', '...') : t('auth.registerButton', '创建账号')}
            </Text>
          </TouchableOpacity>

          <View style={styles.footer}>
            <Text style={styles.footerText}>{t('auth.hasAccount', '已有账号？')}</Text>
            <Link href="/login" style={styles.linkText}>
              {t('auth.goLogin', '去登录')}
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
  form: { gap: 16 },
  input: {
    backgroundColor: '#16213e', borderRadius: 12, paddingHorizontal: 16, paddingVertical: 14,
    fontSize: 16, color: '#e0e0ff', borderWidth: 1, borderColor: '#2a2a4a',
  },
  checkRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  checkLabel: { flex: 1, fontSize: 13, color: '#a0a0c0', lineHeight: 20 },
  link: { color: '#8B5CF6' },
  button: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16,
    alignItems: 'center', marginTop: 8,
  },
  buttonDisabled: { opacity: 0.6 },
  buttonText: { color: '#fff', fontSize: 16, fontWeight: '600' },
  footer: { flexDirection: 'row', justifyContent: 'center', marginTop: 24, gap: 4 },
  footerText: { color: '#6b6b8b', fontSize: 14 },
  linkText: { color: '#8B5CF6', fontSize: 14, fontWeight: '600' },
})