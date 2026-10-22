/**
 * 落地页：Hero（紫色渐变）+ 特性卡片 + 三步流程 + 底部 CTA。
 * 客户端不做 landing_view 埋点（审计：认证流埋点由服务端写入为权威口径，客户端重复上报已移除）。
 */
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/stores/auth'

/** 特性/步骤配置：仅承载 i18n key，文案一律从 en.json 取 */
const FEATURE_KEYS = ['record', 'insights', 'patterns'] as const
const STEP_KEYS = ['one', 'two', 'three'] as const

export default function Landing() {
  const { t } = useTranslation()
  const accessToken = useAuthStore((s) => s.accessToken)
  /** 已登录用户不再引导注册，CTA 直达工作台 */
  const primaryCta = {
    to: accessToken ? '/app' : '/register',
    label: accessToken ? t('nav.dashboard') : t('landing.hero.ctaPrimary'),
  }

  return (
    <div>
      {/* Hero：紫色渐变 + 居中白卡片 */}
      <section className="bg-gradient-to-br from-primary-700 via-primary-500 to-primary-400">
        <div className="container-page py-20 md:py-28 flex justify-center">
          <div className="card max-w-2xl w-full text-center p-10 md:p-14">
            <h1 className="text-3xl md:text-5xl font-bold text-ink leading-tight mb-5">
              {t('landing.hero.title')}
            </h1>
            <p className="text-ink-light text-base md:text-lg mb-8">{t('landing.hero.subtitle')}</p>
            <div className="flex flex-col sm:flex-row justify-center gap-4">
              <Link to={primaryCta.to} className="btn btn-primary px-8 py-3 text-lg">
                {primaryCta.label}
              </Link>
              {!accessToken && (
                <Link to="/login" className="btn btn-secondary px-8 py-3 text-lg">
                  {t('landing.hero.ctaSecondary')}
                </Link>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 特性卡片：hover 上浮 + 阴影加深，延续旧版 .feature-card 手感 */}
      <section className="container-page py-16">
        <h2 className="text-2xl md:text-3xl font-bold text-center mb-10">
          {t('landing.features.title')}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {FEATURE_KEYS.map((key) => (
            <div
              key={key}
              className="card p-8 text-center transition-all duration-300 hover:-translate-y-1 hover:shadow-soft-lg"
            >
              <div className="text-4xl mb-4" aria-hidden="true">
                {t(`landing.features.items.${key}.icon`)}
              </div>
              <h3 className="text-lg font-semibold text-ink mb-3">
                {t(`landing.features.items.${key}.title`)}
              </h3>
              <p className="text-ink-light text-sm">{t(`landing.features.items.${key}.description`)}</p>
            </div>
          ))}
        </div>
      </section>

      {/* 三步流程：浅灰底 + 紫色数字圆，对应旧版 .step-number */}
      <section className="bg-surface-light py-16">
        <div className="container-page">
          <h2 className="text-2xl md:text-3xl font-bold text-center mb-10">
            {t('landing.steps.title')}
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
            {STEP_KEYS.map((key, index) => (
              <div key={key} className="text-center">
                <div className="w-12 h-12 rounded-full bg-primary-500 text-white text-xl font-bold flex items-center justify-center mx-auto mb-4">
                  {index + 1}
                </div>
                <h3 className="text-lg font-semibold text-ink mb-2">
                  {t(`landing.steps.items.${key}.title`)}
                </h3>
                <p className="text-ink-light text-sm max-w-xs mx-auto">
                  {t(`landing.steps.items.${key}.description`)}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 核心卖点：语义记忆（记录越久，越懂你），并内链到公开介绍页 */}
      <section className="container-page py-16">
        <div className="max-w-3xl mx-auto text-center">
          <h2 className="text-2xl md:text-3xl font-bold mb-4">{t('landing.memory.title')}</h2>
          <p className="text-ink-light leading-relaxed mb-6">{t('landing.memory.description')}</p>
          <Link to="/how-it-works" className="text-primary-500 hover:underline font-medium">
            {t('landing.memory.link')} →
          </Link>
        </div>
      </section>

      {/* 底部 CTA：紫底白字 */}
      <section className="bg-primary-500 py-14">
        <div className="container-page text-center">
          <h2 className="text-2xl md:text-3xl font-bold text-white mb-3">{t('landing.cta.title')}</h2>
          <p className="text-white/85 mb-8">{t('landing.cta.subtitle')}</p>
          <Link
            to={primaryCta.to}
            className="btn bg-white text-primary-500 hover:bg-surface-light border border-transparent px-8 py-3 text-lg"
          >
            {primaryCta.label}
          </Link>
        </div>
      </section>
    </div>
  )
}
 