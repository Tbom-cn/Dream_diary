/**
 * 个人中心页面
 */
import { useEffect, useState } from 'react'
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ScrollView, Alert, ActivityIndicator,
} from 'react-native'
import { useTranslation } from 'react-i18next'
import { router } from 'expo-router'
import type { Href } from 'expo-router'
import * as Clipboard from 'expo-clipboard'
import { useAuthStore } from '@/stores/auth'
import { accountApi } from '@/api/stats'
import { SUPPORTED_LANGUAGES } from '@/constants/config'

export default function ProfileScreen() {
  const { t, i18n } = useTranslation()
  const { user, logout, refreshUser, setUser } = useAuthStore()
  const [exporting, setExporting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  // 昵称编辑：与 Web 一致，走 PATCH /account/display-name（1~20 字符）
  const [editingName, setEditingName] = useState(false)
  const [nameInput, setNameInput] = useState('')
  const [savingName, setSavingName] = useState(false)

  useEffect(() => {
    refreshUser()
  }, [])

  const startEditName = () => {
    setNameInput(user?.display_name ?? '')
    setEditingName(true)
  }

  const handleSaveName = async () => {
    if (savingName) return
    const trimmed = nameInput.trim()
    // 空值或未修改：直接退出编辑
    if (!trimmed || trimmed === user?.display_name) {
      setEditingName(false)
      return
    }
    if (!/^[\w\u4e00-\u9fff-]+$/.test(trimmed)) {
      Alert.alert('', t('profile.nicknameInvalid', '昵称仅支持中文、字母、数字、下划线和连字符'))
      return
    }
    setSavingName(true)
    try {
      const updated = await accountApi.updateDisplayName(trimmed)
      setUser(updated)
      setEditingName(false)
    } catch (e: any) {
      Alert.alert(
        t('common.error', '出错了'),
        e?.message ?? t('profile.nicknameFailed', '昵称保存失败，请稍后重试'),
      )
    } finally {
      setSavingName(false)
    }
  }

  const handleLogout = () => {
    Alert.alert(t('auth.logout', '退出登录'), '', [
      { text: t('common.cancel', '取消'), style: 'cancel' },
      {
        text: t('auth.logout', '退出'),
        style: 'destructive',
        onPress: async () => {
          await logout()
        },
      },
    ])
  }

  const handleChangeLanguage = (code: string) => {
    i18n.changeLanguage(code)
  }

  const handleDeleteAccount = () => {
    Alert.alert(
      t('profile.deleteAccount', '注销账号'),
      t('profile.deleteConfirm', '确定注销？数据将在30天后永久删除。'),
      [
        { text: t('common.cancel', '取消'), style: 'cancel' },
        {
          text: t('common.confirm', '确认'),
          style: 'destructive',
          onPress: async () => {
            setDeleting(true)
            try {
              await accountApi.delete()
              // 注销成功：清除本地会话，根布局会自动切回登录页
              await logout()
            } catch (e: any) {
              Alert.alert(
                t('common.error', '出错了'),
                e?.message ?? t('profile.deleteFailed', '注销失败，请稍后重试'),
              )
            } finally {
              setDeleting(false)
            }
          },
        },
      ],
    )
  }

  const handleExportData = async () => {
    if (exporting) return
    setExporting(true)
    try {
      const data = await accountApi.exportData()
      await Clipboard.setStringAsync(JSON.stringify(data, null, 2))
      Alert.alert('', t('profile.exportSuccess', '数据已导出并复制到剪贴板'))
    } catch (e: any) {
      Alert.alert(
        t('common.error', '出错了'),
        e?.message ?? t('profile.exportFailed', '导出失败，请稍后重试'),
      )
    } finally {
      setExporting(false)
    }
  }

  const currentLang = i18n.language ?? 'zh-CN'

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.scroll}>
      {/* 用户信息 */}
      <View style={styles.card}>
        <View style={styles.avatar}>
          <Text style={styles.avatarText}>
            {(user?.display_name?.[0] ?? user?.email?.[0] ?? '?').toUpperCase()}
          </Text>
        </View>

        {editingName ? (
          <View style={styles.nameEditRow}>
            <TextInput
              style={styles.nameInput}
              value={nameInput}
              onChangeText={setNameInput}
              placeholder={t('profile.nicknamePlaceholder', '输入昵称')}
              placeholderTextColor="#6b6b8b"
              maxLength={20}
              autoFocus
              returnKeyType="done"
              onSubmitEditing={handleSaveName}
            />
            <TouchableOpacity onPress={() => setEditingName(false)} disabled={savingName}>
              <Text style={styles.nameCancel}>{t('common.cancel', '取消')}</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={handleSaveName} disabled={savingName}>
              {savingName ? (
                <ActivityIndicator size="small" color="#8B5CF6" />
              ) : (
                <Text style={styles.nameSave}>{t('common.save', '保存')}</Text>
              )}
            </TouchableOpacity>
          </View>
        ) : (
          <View style={styles.nameRow}>
            <Text style={styles.name} numberOfLines={1}>
              {user?.display_name || user?.email || '--'}
            </Text>
            <TouchableOpacity onPress={startEditName} style={styles.editBtn}>
              <Text style={styles.editText}>{t('profile.editNickname', '修改昵称')}</Text>
            </TouchableOpacity>
          </View>
        )}

        {!!user?.display_name && <Text style={styles.email}>{user?.email ?? '--'}</Text>}
        {user?.created_at && (
          <Text style={styles.memberSince}>
            {t('profile.memberSince', '注册时间')}: {new Date(user.created_at).toLocaleDateString()}
          </Text>
        )}
      </View>

      {/* 语言设置 */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>{t('profile.language', '语言')}</Text>
        <View style={styles.langRow}>
          {SUPPORTED_LANGUAGES.map((lang) => (
            <TouchableOpacity
              key={lang.code}
              style={[styles.langBtn, currentLang === lang.code && styles.langActive]}
              onPress={() => handleChangeLanguage(lang.code)}
            >
              <Text style={[styles.langText, currentLang === lang.code && styles.langTextActive]}>
                {lang.label}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
      </View>

      {/* 操作 */}
      <View style={styles.card}>
        <TouchableOpacity
          style={styles.menuItem}
          onPress={() => router.push('/settings/notifications' as Href)}
        >
          <Text style={styles.menuText}>{t('profile.notifications', '消息通知')}</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.menuItem}
          onPress={() => router.push('/settings/community' as Href)}
        >
          <Text style={styles.menuText}>{t('community.settings', '社区设置')}</Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.menuItem} onPress={handleExportData} disabled={exporting}>
          <View style={styles.menuRow}>
            <Text style={styles.menuText}>{t('profile.exportData', '导出数据')}</Text>
            {exporting && <ActivityIndicator size="small" color="#8B5CF6" />}
          </View>
        </TouchableOpacity>
      </View>

      {/* 登出 / 注销 */}
      <View style={[styles.card, { marginTop: 8 }]}>
        <TouchableOpacity style={styles.menuItem} onPress={handleLogout}>
          <Text style={[styles.menuText, { color: '#F59E0B' }]}>{t('auth.logout', '退出登录')}</Text>
        </TouchableOpacity>
        <TouchableOpacity style={styles.menuItem} onPress={handleDeleteAccount} disabled={deleting}>
          <View style={styles.menuRow}>
            <Text style={[styles.menuText, { color: '#EF4444' }]}>{t('profile.deleteAccount', '注销账号')}</Text>
            {deleting && <ActivityIndicator size="small" color="#EF4444" />}
          </View>
        </TouchableOpacity>
      </View>

      <Text style={styles.version}>Dream Diary v1.0.0</Text>
    </ScrollView>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  scroll: { padding: 16, paddingBottom: 40 },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 20, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  avatar: {
    width: 64, height: 64, borderRadius: 32, backgroundColor: '#8B5CF6',
    justifyContent: 'center', alignItems: 'center', alignSelf: 'center', marginBottom: 12,
  },
  avatarText: { color: '#fff', fontSize: 24, fontWeight: '700' },
  nameRow: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    gap: 8, marginBottom: 4,
  },
  name: { fontSize: 16, fontWeight: '600', color: '#e0e0ff', maxWidth: 200 },
  editBtn: {
    paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8,
    borderWidth: 0.5, borderColor: '#8B5CF6',
  },
  editText: { fontSize: 12, color: '#8B5CF6' },
  nameEditRow: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center',
    gap: 10, marginBottom: 4,
  },
  nameInput: {
    flex: 1, maxWidth: 190, paddingHorizontal: 10, paddingVertical: 6,
    borderRadius: 8, backgroundColor: '#1a1a2e', borderWidth: 0.5,
    borderColor: '#2a2a4a', color: '#e0e0ff', fontSize: 15, textAlign: 'center',
  },
  nameCancel: { fontSize: 13, color: '#6b6b8b' },
  nameSave: { fontSize: 13, color: '#8B5CF6', fontWeight: '600' },
  email: { fontSize: 12, color: '#6b6b8b', textAlign: 'center', marginBottom: 4 },
  memberSince: { fontSize: 12, color: '#6b6b8b', textAlign: 'center' },
  sectionTitle: { fontSize: 14, fontWeight: '600', color: '#a0a0c0', marginBottom: 12 },
  langRow: { flexDirection: 'row', gap: 8 },
  langBtn: {
    flex: 1, paddingVertical: 10, borderRadius: 8, alignItems: 'center',
    backgroundColor: '#1a1a2e', borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  langActive: { backgroundColor: '#8B5CF6', borderColor: '#8B5CF6' },
  langText: { fontSize: 13, color: '#a0a0c0', fontWeight: '500' },
  langTextActive: { color: '#fff' },
  menuItem: { paddingVertical: 14, borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a' },
  menuRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  menuText: { fontSize: 15, color: '#e0e0ff' },
  version: { fontSize: 12, color: '#4a4a6a', textAlign: 'center', marginTop: 24 },
})