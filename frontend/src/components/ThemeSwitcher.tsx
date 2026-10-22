/**
 * 主题切换器：下拉选择 warm（暖金）/ cool（冷紫）。
 * 切换时调用 store.setTheme → 更新 localStorage + 设置 <html data-theme>。
 */
import { useTranslation } from 'react-i18next'
import { useThemeStore, THEME_ORDER, type ThemeId } from '@/stores/theme'

export default function ThemeSwitcher({ className = '' }: { className?: string }) {
  const { t } = useTranslation()
  const theme = useThemeStore((s) => s.theme)
  const setTheme = useThemeStore((s) => s.setTheme)

  return (
    <select
      aria-label={t('nav.theme')}
      value={theme}
      onChange={(e) => setTheme(e.target.value as ThemeId)}
      className={`text-sm text-ink bg-white border border-surface-dark rounded px-2 py-1.5 cursor-pointer transition-colors duration-300 hover:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500 ${className}`}
    >
      {THEME_ORDER.map((id) => (
        <option key={id} value={id}>
          {t(`nav.themes.${id}`)}
        </option>
      ))}
    </select>
  )
}