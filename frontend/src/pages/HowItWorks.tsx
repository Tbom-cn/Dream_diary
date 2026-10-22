/**
 * 公开介绍页（/how-it-works）：解释「记录越久，越懂你」背后的语义记忆机制。
 *
 * 正文存放在 src/content/seo/howItWorks.ts，按语言分组；
 * FAQ 的可见文案与 FAQPage 结构化数据同源，页面卸载时移除结构化数据。
 * 页面的 title / description / canonical / hreflang 由 SeoManager 统一写入（见 src/lib/seo.ts）。
 */
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { HOW_IT_WORKS, type ContentLanguage } from '@/content/seo/howItWorks'
import { applyJsonLd, SITE_URL } from '@/lib/seo'
import { useAuthStore } from '@/stores/auth'

/** 把 i18n 的语言代码收敛到内容页支持的三种语言 */
function normalizeLanguage(language: string): ContentLanguage {
  if (language.startsWith('zh')) return 'zh-CN'
  if (language.startsWith('ja')) return 'ja-JP'
  return 'en-US'
}

export default function HowItWorks() {
  const { t, i18n } = useTranslation()
  const language = normalizeLanguage(i18n.language)
  const doc = HOW_IT_WORKS[language]
  const accessToken = useAuthStore((s) => s.accessToken)
  /** 已登录用户不再引导注册，CTA 直达工作台 */
  const primaryCta = {
    to: accessToken ? '/app' : '/register',
    label: accessToken ? t('nav.dashboard') : doc.ctaButton,
  }

  // 切换语言时回到顶部，避免停留在上一页的滚动位置
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [language])

  // FAQPage 结构化数据：与页面可见问答同源；卸载时移除，避免残留到其他页面
  useEffect(() => {
    applyJsonLd({
      '@context': 'https://schema.org',
      '@type': 'FAQPage',
      '@id': `${SITE_URL}/how-it-works#faq`,
      inLanguage: language,
      mainEntity: doc.faq.map((item) => ({
        '@type': 'Question',
        name: item.question,
        acceptedAnswer: { '@type': 'Answer', text: item.answer },
      })),
    })
    return () => applyJsonLd(undefined)
  }, [doc, language])

  return (
    <div className="container-page py-12">
      <article className="max-w-3xl mx-auto">
        <h1 className="text-3xl font-bold text-ink mb-2">{doc.title}</h1>
        <p className="text-sm text-ink-light mb-8">
          {t('legal.updatedAt', { date: doc.updatedAt })}
        </p>

        <p className="text-ink leading-relaxed mb-10">{doc.intro}</p>

        <div className="space-y-8">
          {doc.sections.map((section) => (
            <section key={section.heading}>
              <h2 className="text-xl font-semibold text-ink mb-3">{section.heading}</h2>
              <div className="space-y-3 text-ink-light leading-relaxed">
                {section.blocks.map((block, blockIndex) =>
                  block.type === 'p' ? (
                    <p key={blockIndex}>{block.text}</p>
                  ) : (
                    <ul key={blockIndex} className="list-disc pl-5 space-y-2">
                      {block.items.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  ),
                )}
              </div>
            </section>
          ))}
        </div>

        {/* FAQ：可见问答与 FAQPage 结构化数据同源 */}
        <section className="mt-12">
          <h2 className="text-xl font-semibold text-ink mb-4">{doc.faqTitle}</h2>
          <div className="space-y-5">
            {doc.faq.map((item) => (
              <div key={item.question}>
                <h3 className="font-semibold text-ink mb-2">{item.question}</h3>
                <p className="text-ink-light leading-relaxed">{item.answer}</p>
              </div>
            ))}
          </div>
        </section>

        {/* 底部 CTA：与落地页一致的主行动按钮 */}
        <section className="mt-12 p-8 rounded-2xl bg-surface-light text-center">
          <h2 className="text-lg font-semibold text-ink mb-2">{doc.ctaTitle}</h2>
          <p className="text-ink-light text-sm mb-6">{doc.ctaText}</p>
          <Link to={primaryCta.to} className="btn btn-primary px-8 py-3">
            {primaryCta.label}
          </Link>
        </section>

        <p className="mt-8">
          <Link to="/" className="text-sm text-primary-500 hover:underline">
            ← {t('legal.backHome')}
          </Link>
        </p>
      </article>
    </div>
  )
}
