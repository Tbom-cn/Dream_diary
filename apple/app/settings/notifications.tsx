/**
 * 消息通知设置页
 *
 * 提供两类提醒：
 * - 定期：每日固定时刻提醒记录梦境；
 * - 不定期：在预排时间窗内随机时刻提醒。
 * 设置保存后会立即重建本地通知，并把设备 Expo push token 上报后端以接收远程推送。
 */
import { useEffect, useState } from 'react'
import {
  View, Text, TouchableOpacity, StyleSheet, ScrollView, Switch, Alert, Linking,
} from 'react-native'
import { router } from 'expo-router'
import { useTranslation } from 'react-i18next'
import { useSettingsStore } from '@/stores/settings'
import {
  ensureNotificationPermission,
  syncLocalReminders,
  ensureAndroidChannel,
} from '@/services/notifications'

const MINUTE_STEP = 15

/** 在 24 小时制内按分钟偏移并自动进位 */
function shiftTime(hour: number, minute: number, deltaMinutes: number) {
  const total = ((hour * 60 + minute + deltaMinutes) % 1440 + 1440) % 1440
  return { hour: Math.floor(total / 60), minute: total % 60 }
}

function pad(n: number): string {
  return n < 10 ? `0${n}` : String(n)
}

export default function NotificationSettingsScreen() {
  const { t } = useTranslation()
  const { notification, hydrated, hydrate, setNotificationPrefs } = useSettingsStore()

  const [enabled, setEnabled] = useState(notification.enabled)
  const [dailyEnabled, setDailyEnabled] = useState(notification.dailyEnabled)
  const [time, setTime] = useState({ hour: notification.dailyHour, minute: notification.dailyMinute })
  const [occasionalEnabled, setOccasionalEnabled] = useState(notification.occasionalEnabled)
  const [saving, setSaving] = useState(false)

  // 首次进入时从本地存储恢复设置
  useEffect(() => {
    if (!hydrated) hydrate()
  }, [hydrated])

  // store 水合完成后同步到本地草稿状态
  useEffect(() => {
    if (!hydrated) return
    setEnabled(notification.enabled)
    setDailyEnabled(notification.dailyEnabled)
    setTime({ hour: notification.dailyHour, minute: notification.dailyMinute })
    setOccasionalEnabled(notification.occasionalEnabled)
  }, [hydrated])

  /** 打开总开关时申请通知权限；被拒绝则回滚并引导到系统设置 */
  const handleToggleEnabled = async (next: boolean) => {
    if (!next) {
      setEnabled(false)
      return
    }
    const granted = await ensureNotificationPermission()
    if (!granted) {
      Alert.alert(t('notifications.title', '消息通知'), t('notifications.permissionDenied'), [
        { text: t('common.cancel', '取消'), style: 'cancel' },
        {
          text: t('notifications.openSettings', '前往系统设置'),
          onPress: () => { Linking.openSettings() },
        },
      ])
      return
    }
    await ensureAndroidChannel()
    setEnabled(true)
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      const prefs = {
        enabled,
        dailyEnabled,
        dailyHour: time.hour,
        dailyMinute: time.minute,
        occasionalEnabled,
      }
      await setNotificationPrefs(prefs)
      await syncLocalReminders(prefs)
      Alert.alert('', t('notifications.saved', '设置已保存'), [
        { text: t('common.ok', '确定'), onPress: () => router.back() },
      ])
    } catch {
      Alert.alert(t('common.error', '出错了'), t('common.networkError', '网络连接失败，请稍后重试'))
    } finally {
      setSaving(false)
    }
  }

  const disabled = !enabled

  return (
    <View style={styles.container}>
      {/* 顶部导航 */}
      <View style={styles.header}>
        <TouchableOpacity style={styles.backBtn} onPress={() => router.back()}>
          <Text style={styles.backText}>‹ {t('common.back', '返回')}</Text>
        </TouchableOpacity>
        <Text style={styles.headerTitle}>{t('notifications.title', '消息通知')}</Text>
        <View style={styles.backBtn} />
      </View>

      <ScrollView contentContainerStyle={styles.scroll}>
        {/* 总开关 */}
        <View style={styles.card}>
          <View style={styles.row}>
            <View style={styles.rowTextWrap}>
              <Text style={styles.rowTitle}>{t('notifications.enable', '开启通知')}</Text>
              <Text style={styles.rowHint}>{t('notifications.enableHint')}</Text>
            </View>
            <Switch
              value={enabled}
              onValueChange={handleToggleEnabled}
              trackColor={{ false: '#2a2a4a', true: '#8B5CF6' }}
              thumbColor="#fff"
            />
          </View>
        </View>

        {/* 定期提醒 */}
        <View style={[styles.card, disabled && styles.cardDisabled]}>
          <View style={styles.row}>
            <View style={styles.rowTextWrap}>
              <Text style={styles.rowTitle}>{t('notifications.dailyTitle', '每日定时提醒')}</Text>
              <Text style={styles.rowHint}>{t('notifications.dailyHint')}</Text>
            </View>
            <Switch
              value={dailyEnabled}
              disabled={disabled}
              onValueChange={setDailyEnabled}
              trackColor={{ false: '#2a2a4a', true: '#8B5CF6' }}
              thumbColor="#fff"
            />
          </View>

          <Text style={styles.subLabel}>{t('notifications.reminderTime', '提醒时间')}</Text>
          <View style={styles.timeRow}>
            <TouchableOpacity
              style={[styles.stepBtn, (disabled || !dailyEnabled) && styles.stepBtnDisabled]}
              disabled={disabled || !dailyEnabled}
              onPress={() => setTime(shiftTime(time.hour, time.minute, -60))}
            >
              <Text style={styles.stepText}>-1{t('notifications.hour', '时')}</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.stepBtn, (disabled || !dailyEnabled) && styles.stepBtnDisabled]}
              disabled={disabled || !dailyEnabled}
              onPress={() => setTime(shiftTime(time.hour, time.minute, -MINUTE_STEP))}
            >
              <Text style={styles.stepText}>-{MINUTE_STEP}{t('notifications.minute', '分')}</Text>
            </TouchableOpacity>

            <Text style={styles.timeValue}>{pad(time.hour)}:{pad(time.minute)}</Text>

            <TouchableOpacity
              style={[styles.stepBtn, (disabled || !dailyEnabled) && styles.stepBtnDisabled]}
              disabled={disabled || !dailyEnabled}
              onPress={() => setTime(shiftTime(time.hour, time.minute, MINUTE_STEP))}
            >
              <Text style={styles.stepText}>+{MINUTE_STEP}{t('notifications.minute', '分')}</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.stepBtn, (disabled || !dailyEnabled) && styles.stepBtnDisabled]}
              disabled={disabled || !dailyEnabled}
              onPress={() => setTime(shiftTime(time.hour, time.minute, 60))}
            >
              <Text style={styles.stepText}>+1{t('notifications.hour', '时')}</Text>
            </TouchableOpacity>
          </View>
        </View>

        {/* 不定期提醒 */}
        <View style={[styles.card, disabled && styles.cardDisabled]}>
          <View style={styles.row}>
            <View style={styles.rowTextWrap}>
              <Text style={styles.rowTitle}>{t('notifications.occasionalTitle', '随机提醒')}</Text>
              <Text style={styles.rowHint}>{t('notifications.occasionalHint')}</Text>
            </View>
            <Switch
              value={occasionalEnabled}
              disabled={disabled}
              onValueChange={setOccasionalEnabled}
              trackColor={{ false: '#2a2a4a', true: '#8B5CF6' }}
              thumbColor="#fff"
            />
          </View>
        </View>

        {disabled && (
          <Text style={styles.disabledHint}>{t('notifications.disabledHint')}</Text>
        )}

        {/* 保存 */}
        <TouchableOpacity
          style={[styles.saveBtn, saving && { opacity: 0.6 }]}
          onPress={handleSave}
          disabled={saving}
        >
          <Text style={styles.saveBtnText}>{t('common.save', '保存')}</Text>
        </TouchableOpacity>
      </ScrollView>
    </View>
  )
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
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
  cardDisabled: { opacity: 0.55 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  rowTextWrap: { flex: 1, paddingRight: 12 },
  rowTitle: { fontSize: 15, color: '#e0e0ff', fontWeight: '600', marginBottom: 4 },
  rowHint: { fontSize: 12, color: '#6b6b8b', lineHeight: 17 },
  subLabel: { fontSize: 13, color: '#a0a0c0', marginTop: 16, marginBottom: 8 },
  timeRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  stepBtn: {
    paddingHorizontal: 10, paddingVertical: 8, borderRadius: 8,
    backgroundColor: '#1a1a2e', borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  stepBtnDisabled: { opacity: 0.5 },
  stepText: { color: '#a0a0c0', fontSize: 12 },
  timeValue: { color: '#fff', fontSize: 22, fontWeight: '700', letterSpacing: 1 },
  disabledHint: { color: '#6b6b8b', fontSize: 12, textAlign: 'center', marginBottom: 12 },
  saveBtn: {
    backgroundColor: '#8B5CF6', borderRadius: 12, paddingVertical: 16,
    alignItems: 'center', marginTop: 12,
  },
  saveBtnText: { color: '#fff', fontSize: 16, fontWeight: '600' },
})
