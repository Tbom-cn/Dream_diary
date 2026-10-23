/**
 * i18n 国际化配置（基于 i18next + react-i18next）
 * 支持语言：中文（zh-CN）、英文（en-US）、日文（ja-JP）
 */
import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import * as Localization from 'expo-localization'
import en from './en.json'
import zh from './zh.json'
import ja from './ja.json'

const resources = {
  'en-US': { translation: en },
  'zh-CN': { translation: zh },
  'ja-JP': { translation: ja },
}

/** 获取设备首选语言（仅限支持的语言） */
function getDeviceLanguage(): string {
  const locales = Localization.getLocales()
  if (!locales || locales.length === 0) return 'en-US'

  const deviceLang = locales[0].languageCode ?? 'en'
  // zh 族映射到 zh-CN
  if (deviceLang === 'zh') return 'zh-CN'
  // ja → ja-JP
  if (deviceLang === 'ja') return 'ja-JP'
  // en → en-US
  if (deviceLang === 'en') return 'en-US'

  return 'en-US'
}

i18n.use(initReactI18next).init({
  resources,
  lng: getDeviceLanguage(),
  fallbackLng: 'en-US',
  interpolation: { escapeValue: false },
  // Hermes 未内置 Intl.PluralRules，用 v3 复数规则；否则 i18next 会在启动时打印
  // "Your environment seems not to be Intl API compatible" 警告条。
  compatibilityJSON: 'v3',
})

export default i18n

/** 获取当前内容语言（用于 API 参数） */
export function contentLanguage(): string {
  return i18n.language ?? 'en-US'
}