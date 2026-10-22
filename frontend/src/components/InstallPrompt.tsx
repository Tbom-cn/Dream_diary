/**
 * PWA 安装引导条：未安装时在底部浮出「安装到桌面 / 添加到主屏幕」提示。
 * - Chromium 系：点「安装应用」唤起浏览器原生安装弹窗；
 * - iOS Safari：展示「分享 → 添加到主屏幕」手动指引（无安装按钮）；
 * - 鸿蒙 / 华为浏览器：展示浏览器菜单「添加到桌面」手动指引（原生弹窗不可用）；
 * - 用户关闭后进入静默期（见 src/lib/installPrompt.ts）。
 *
 * 与「新版本提示条」（UpdateBanner）共用底部位置，由 App 以 suppressed 保证互斥。
 */
import { useTranslation } from 'react-i18next'
import { useInstallPrompt } from '@/lib/installPrompt'

export default function InstallPrompt({ suppressed = false }: { suppressed?: boolean }) {
  const { t } = useTranslation()
  const { visible, canPromptInstall, manualKind, promptInstall, dismiss } = useInstallPrompt()

  const hint =
    manualKind === 'ios'
      ? t('app.installManualIosHint')
      : manualKind === 'menu'
        ? t('app.installManualMenuHint')
        : t('app.installHint')

  if (suppressed || !visible) return null

  return (
    <div
      role="dialog"
      aria-label={t('app.installTitle')}
      className="fixed bottom-4 inset-x-4 z-50 flex items-start gap-3 rounded-xl border border-surface-dark bg-white p-4 shadow-soft-lg sm:left-auto sm:right-6 sm:w-96"
    >
      <img
        src="/icon-192x192.png"
        alt=""
        width={40}
        height={40}
        className="h-10 w-10 shrink-0 rounded-lg"
      />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-ink">{t('app.installTitle')}</p>
        <p className="mt-1 text-xs text-ink-light">{hint}</p>
        <div className="mt-3 flex items-center gap-3">
          {canPromptInstall && (
            <button
              type="button"
              onClick={() => void promptInstall()}
              className="btn btn-primary !px-4 !py-1.5 text-sm"
            >
              {t('app.installAction')}
            </button>
          )}
          <button
            type="button"
            onClick={dismiss}
            className="cursor-pointer text-xs text-ink-light transition-colors hover:text-ink"
          >
            {t('app.installDismiss')}
          </button>
        </div>
      </div>
    </div>
  )
}
