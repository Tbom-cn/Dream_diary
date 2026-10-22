/**
 * i18n 初始化：默认英语（en-US），支持切换中文（zh-CN）/日文（ja-JP），用户选择持久化到 localStorage。
 * 新增语言：在 SUPPORTED_LANGUAGES 追加条目，并在本目录补充对应 JSON 资源文件。
 * 全部 UI 文案必须通过 t('key') 引用，禁止硬编码。
 *
 * 语言直达：允许通过 ?lang=zh-CN、?lang=ja-JP 指定语言（供搜索引擎抓取不同语言版本，
 * 见 sitemap.xml 与 hreflang）。URL 参数只影响本次访问，不写入 localStorage，
 * 避免覆盖用户在站内的语言偏好。
 */
import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import en from './en.json'
import zh from './zh.json'
import ja from './ja.json'

/** 支持的语言列表（label 用该语言自称，直接展示在切换器中） */
export const SUPPORTED_LANGUAGES = [
  { code: 'en-US', label: 'English' },
  { code: 'zh-CN', label: '中文' },
  { code: 'ja-JP', label: '日本語' },
] as const

export const DEFAULT_LANGUAGE = 'en-US'

const LANGUAGE_STORAGE_KEY = 'dream-diary-language'

/** 是否为受支持的语言代码 */
function isSupported(code: string | null): code is string {
  return !!code && SUPPORTED_LANGUAGES.some((l) => l.code === code)
}

/** 读取 URL 上的 ?lang= 直达参数；非法或缺失返回 null */
function resolveUrlLanguage(): string | null {
  try {
    const param = new URLSearchParams(window.location.search).get('lang')
    return isSupported(param) ? param : null
  } catch {
    return null
  }
}

/** 解析初始语言：优先 URL 直达参数，其次用户上次选择，最后回退默认英语 */
function resolveInitialLanguage(): string {
  const fromUrl = resolveUrlLanguage()
  if (fromUrl) return fromUrl
  try {
    const saved = localStorage.getItem(LANGUAGE_STORAGE_KEY)
    if (isSupported(saved)) {
      return saved
    }
  } catch {
    /* localStorage 不可用时使用默认语言 */
  }
  return DEFAULT_LANGUAGE
}

i18n.use(initReactI18next).init({
  resources: {
    'en-US': { translation: en },
    'zh-CN': { translation: zh },
    'ja-JP': { translation: ja },
  },
  lng: resolveInitialLanguage(),
  fallbackLng: DEFAULT_LANGUAGE,
  interpolation: {
    // React 已默认防 XSS，无需 i18next 二次转义
    escapeValue: false,
  },
})

/** 切换语言并持久化；同步 <html lang> 便于无障碍与字体回退 */
export function changeLanguage(code: string): void {
  if (!SUPPORTED_LANGUAGES.some((l) => l.code === code)) return
  i18n.changeLanguage(code)
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, code)
  } catch {
    /* 持久化失败不影响本次会话切换 */
  }
  document.documentElement.lang = code
}

// 首次加载即同步 <html lang>
document.documentElement.lang = resolveInitialLanguage()

export default i18n
