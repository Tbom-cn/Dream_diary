/**
 * 法律文档页（/terms 与 /privacy 共用）。
 *
 * 正文存放在 src/content/legal 下的数据文件里，按语言分组；
 * 本组件依据当前界面语言选取对应版本，并自动为章节编号。
 */
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { PRIVACY } from '@/content/legal/privacy'
import { TERMS } from '@/content/legal/terms'
import {
  LEGAL_CONTACT_EMAIL,
  type LegalDocSet,
  type LegalKind,
  type LegalLanguage,
} from '@/content/legal'

/** 把 i18n 的语言代码收敛到法律文档支持的三种语言 */
function normalizeLanguage(language: string): LegalLanguage {
  if (language.startsWith('zh')) return 'zh-CN'
  if (language.startsWith('ja')) return 'ja-JP'
  return 'en-US'
}

const DOC_SETS: Record<LegalKind, LegalDocSet> = {
  terms: TERMS,
  privacy: PRIVACY,
}

export default function Legal({ kind }: { kind: LegalKind }) {
  const { t, i18n } = useTranslation()
  const language = normalizeLanguage(i18n.language)
  const doc = DOC_SETS[kind][language]

  // 切换文档或语言时回到顶部，避免停留在上一页的滚动位置
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [kind, language])

  return (
    <div className="container-page py-12">
      <article className="max-w-3xl mx-auto">
        <h1 className="text-3xl font-bold text-ink mb-2">{doc.title}</h1>
        <p className="text-sm text-ink-light mb-8">
          {t('legal.updatedAt', { date: doc.updatedAt })}
        </p>

        <p className="text-ink leading-relaxed mb-10">{doc.summary}</p>

        <div className="space-y-8">
          {doc.sections.map((section, index) => (
            <section key={section.heading}>
              <h2 className="text-xl font-semibold text-ink mb-3">
                {index + 1}. {section.heading}
              </h2>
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

        {/* 联系方式：说明书末尾固定展示可点击邮箱 */}
        <div className="mt-12 pt-6 border-t border-surface-dark">
          <h2 className="text-lg font-semibold text-ink mb-2">{t('legal.contactTitle')}</h2>
          <p className="text-ink-light mb-2">{t('legal.contactIntro')}</p>
          <a
            href={`mailto:${LEGAL_CONTACT_EMAIL}`}
            className="text-primary-500 hover:underline"
          >
            {LEGAL_CONTACT_EMAIL}
          </a>
        </div>

        <p className="mt-8">
          <Link to="/" className="text-sm text-primary-500 hover:underline">
            ← {t('legal.backHome')}
          </Link>
        </p>
      </article>
    </div>
  )
}
