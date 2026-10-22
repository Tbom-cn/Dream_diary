/**
 * 语言切换器：从 SUPPORTED_LANGUAGES 渲染下拉框，切换后由 changeLanguage 持久化。
 * 新增语言只需在 i18n/index.ts 的 SUPPORTED_LANGUAGES 中追加条目并补充资源文件。
 */
import { useTranslation } from 'react-i18next'
import { changeLanguage, SUPPORTED_LANGUAGES } from '@/i18n'

export default function LanguageSwitcher({ className = '' }: { className?: string }) {
  const { t, i18n } = useTranslation()
  const current = SUPPORTED_LANGUAGES.some((l) => l.code === i18n.language)
    ? i18n.language
    : SUPPORTED_LANGUAGES[0].code

  return (
    <select
      aria-label={t('nav.language')}
      value={current}
      onChange={(e) => changeLanguage(e.target.value)}
      className={`text-sm text-ink bg-white border border-surface-dark rounded px-2 py-1.5 cursor-pointer transition-colors duration-300 hover:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500 ${className}`}
    >
      {SUPPORTED_LANGUAGES.map((l) => (
        <option key={l.code} value={l.code}>
          {l.label}
        </option>
      ))}
    </select>
  )
}
