/**
 * 线上新版本提示条：探测到服务器部署了新版本后，底部浮出提示，
 * 用户点击"立即更新"整页刷新（reload 后停留在当前 URL，SPA 路由不变）。
 * 展示与否由 App 传入（与安装引导条共用底部位置，需互斥）。
 */
import { useTranslation } from 'react-i18next'

export default function UpdateBanner({ show }: { show: boolean }) {
  const { t } = useTranslation()
  if (!show) return null
  return (
    <div
      role="status"
      className="fixed bottom-4 inset-x-4 sm:left-auto sm:right-6 z-50 flex items-center justify-between gap-4 rounded-xl bg-primary-600 px-4 py-3 text-white shadow-soft-lg"
    >
      <p className="text-sm">{t('app.updateAvailable')}</p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="shrink-0 cursor-pointer rounded-full bg-white px-3 py-1.5 text-sm font-medium text-primary-700 transition-colors hover:bg-primary-50"
      >
        {t('app.updateNow')}
      </button>
    </div>
  )
}
