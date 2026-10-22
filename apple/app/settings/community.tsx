/**
 * 社区设置页
 *
 * 支持：
 * - 默认公开分享开关（新梦境是否默认分享到社区）；
 * - 设置展示名称（社区中显示的名字）；
 * - 查看当前匿名标识（由后端生成，用于未设置展示名称时）。
 */
import { useEffect, useState } from 'react'
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ScrollView,
  Switch, Alert, ActivityIndicator,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { communityApi } from '@/api/community'
import type { CommunitySettings } from '@/types'

export default function CommunitySettingsScreen() {
  const { t } = useTranslation()
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [settings, setSettings] = useState<CommunitySettings | null>(null)
  const [defaultPublic, setDefaultPublic] = useState(false)
  const [displayName, setDisplayName] = useState('')

  useEffect(() => {
    const load = async () => {
      try {
        const data = await communityApi.settings()
        setSettings(data)
        setDefaultPublic(data.community_default_public)
        setDisplayName(data.display_name ?? '')
      } catch (e: any) {
        Alert.alert(t('common.error', '出错了'), e?.message ?? t('common.networkError', '网络连接失败，请稍后重试'))
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const handleSave = async () => {
    setSaving(true)
    try {
      const updated = await communityApi.updateSettings({
        community_default_public: defaultPublic,
        display_name: displayName.trim() || null,
      })
      setSettings(updated)
      setDisplayName(updated.display_name ?? '')
      Alert.alert('', t('community.settingsSaved', '社区设置已保存'), [
        { text: t('common.ok', '确定'), onPress: () => router.back() },
      ])
    } catch (e: any) {
      Alert.alert(t('common.error', '出错了'), e?.message ?? t('common.networkError', '网络连接失败，请稍后重试'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <View style={styles.container}>
      {/* 顶部导航 */}
      <View style={styles.header}>
        <TouchableOpacity style={styles.backBtn} onPress={() => router.back()}>
          <Text style={styles.backText}>‹ {t('common.back', '返回')}</Text>
        </TouchableOpacity>
        <Text style={styles.headerTitle}>{t('community.settings', '社区设置')}</Text>
        <View style={styles.backBtn} />
      </View>

      {loading ? (
        <View style={styles.centered}>
          <ActivityIndicator size="large" color="#8B5CF6" />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          {/* 默认公开分享 */}
          <View style={styles.card}>
            <View style={styles.row}>
              <View style={styles.rowTextWrap}>
                <Text style={styles.rowTitle}>{t('community.defaultPublic', '默认公开分享')}</Text>
                <Text style={styles.rowHint}>
                  {t('community.defaultPublicHint', '开启后，新记录的梦境默认分享到社区')}
                </Text>
              </View>
              <Switch
                value={defaultPublic}
                onValueChange={setDefaultPublic}
                trackColor={{ false: '#2a2a4a', true: '#8B5CF6' }}
                thumbColor="#fff"
              />
            </View>
          </View>

          {/* 展示名称 */}
          <View style={styles.card}>
            <Text style={styles.rowTitle}>{t('community.displayName', '展示名称')}</Text>
            <Text style={styles.rowHint}>
              {t('community.displayNameHint', '社区中展示的名字，留空则使用匿名标识')}
            </Text>
            <TextInput
              style={styles.input}
              placeholder={t('community.displayNamePlaceholder', '输入展示名称')}
              placeholderTextColor="#6b6b8b"
              value={displayName}
              onChangeText={setDisplayName}
              maxLength={32}
            />
          </View>

          {/* 匿名标识 */}
          {settings?.anonymous_alias && (
            <View style={styles.card}>
              <Text style={styles.rowTitle}>{t('community.anonymousAlias', '匿名标识')}</Text>
              <Text style={styles.alias}>{settings.anonymous_alias}</Text>
            </View>
          )}

          {/* 保存 */}
          <TouchableOpacity
            style={[styles.saveBtn, saving && { opacity: 0.6 }]}
            onPress={handleSave}
            disabled={saving}
          >
            {saving ? (
              <ActivityIndicator color="#fff" />
            ) : (
              <Text style={styles.saveBtnText}>{t('common.save', '保存')}</Text>
            )}
          </TouchableOpacity>
        </ScrollView>
      )}
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#1a1a2e' },
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    paddingHorizontal: 12, paddingTop: 56, paddingBottom: 12,
    borderBottomWidth: 0.5, borderBottomColor: '#2a2a4a',
  },
  backBtn: { minWidth: 72 },
  backText: { color: '#8B5CF6', fontSize: 16 },
  headerTitle: { color: '#e0e0ff', fontSize: 17, fontWeight: '600' },
  scroll: { padding: 16, paddingBottom: 40 },
  card: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16, marginBottom: 12,
    borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  rowTextWrap: { flex: 1, paddingRight: 12 },
  rowTitle: { fontSize: 15, color: '#e0e0ff', fontWeight: '600', marginBottom: 4 },
  rowHint: { fontSize: 12, color: '#6b6b8b', lineHeight: 17 },
  input: {
    marginTop: 12, backgroundColor: '#1a1a2e', borderRadius: 12, paddingHorizontal: 16,
    paddingVertical: 12, fontSize: 15, color: '#e0e0ff', borderWidth: 1, borderColor: '#2a2a4a',
  },
  alias: { fontSize: 14, color: '#c4b5fd', marginTop: 8 },
  saveBtn: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16,
    alignItems: 'center', marginTop: 12,
  },
  saveBtnText: { color: '#fff', fontSize: 16, fontWeight: '600' },
})
