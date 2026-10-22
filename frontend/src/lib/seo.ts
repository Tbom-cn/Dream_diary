/**
 * 全站 SEO 基础层（无 SSR 的 SPA，运行时接管文档元信息）。
 *
 * 核心定位：记录越久，越懂你 —— 每条梦境都会生成向量进入个人语义记忆，
 * 解读时检索的是该用户自己的历史梦境，因此记录越多、关联越强。
 *
 * 收录策略（与 robots.txt / sitemap.xml 保持一致）：
 * - 本 SPA 内仅公开品牌页可索引：/、/how-it-works、/terms、/privacy；
 * - 其余路由（/app/*、/login、/verify-email 等）一律 noindex，避免私有内容进索引；
 * - 分享落地页 /s/{token} 由后端单独渲染（不经本模块），对搜索引擎开放。
 *
 * 多语言：默认英语（en-US）用裸路径，中文/日文以 ?lang=xx-XX 直达，
 * 使 hreflang 指向内容真实不同的地址（爬虫没有 localStorage，行为稳定）。
 */
import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES } from '@/i18n'

/** 站点正式域名（与 deploy/nginx 配置、法律文档中的地址一致） */
export const SITE_URL = 'https://dream.colorisland.net'

/** 站点默认分享图 */
const DEFAULT_OG_IMAGE = `${SITE_URL}/icon-512x512.png`

/** 可被搜索引擎收录的公开路由 → i18n 文案键后缀（seo.pages.<key>） */
const PUBLIC_ROUTES: Record<string, string> = {
  '/': 'home',
  '/how-it-works': 'howItWorks',
  '/terms': 'terms',
  '/privacy': 'privacy',
}

/** 公开页判断：命中即按 seo.pages.<key> 输出标题与描述 */
export function publicRouteKey(pathname: string): string | null {
  const normalized = pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
  return PUBLIC_ROUTES[normalized] ?? null
}

/** 生成某语言下的页面地址：默认语言不带参数，其余追加 ?lang=<code> */
export function localeUrl(path: string, language: string): string {
  if (language === DEFAULT_LANGUAGE) return `${SITE_URL}${path}`
  return `${SITE_URL}${path}?lang=${encodeURIComponent(language)}`
}

/** 按属性写入（或复用）一个 meta 标签；content 为 undefined 时移除该标签 */
function setMeta(attribute: 'name' | 'property', key: string, content?: string): void {
  const selector = `meta[${attribute}="${key}"]`
  const existing = document.head.querySelector<HTMLMetaElement>(selector)
  if (content === undefined) {
    existing?.remove()
    return
  }
  const el = existing ?? document.createElement('meta')
  el.setAttribute(attribute, key)
  el.setAttribute('content', content)
  if (!existing) document.head.appendChild(el)
}

/** 写入（或复用）一个 link 标签 */
function setLink(rel: string, href: string, hreflang?: string): HTMLLinkElement {
  const selector = hreflang
    ? `link[rel="${rel}"][hreflang="${hreflang}"]`
    : `link[rel="${rel}"]`
  const existing = document.head.querySelector<HTMLLinkElement>(selector)
  const el = existing ?? document.createElement('link')
  el.setAttribute('rel', rel)
  el.setAttribute('href', href)
  if (hreflang) el.setAttribute('hreflang', hreflang)
  if (!existing) document.head.appendChild(el)
  return el
}

/** 移除全部 hreflang alternate（切换路由时避免残留上一页的语言关系） */
function clearAlternates(): void {
  document.head
    .querySelectorAll('link[rel="alternate"][hreflang]')
    .forEach((el) => el.remove())
}

/** 按当前页重写 canonical 与 hreflang alternates（仅公开页调用） */
function applyAlternates(path: string, language: string): void {
  clearAlternates()
  setLink('canonical', localeUrl(path, language))
  for (const { code } of SUPPORTED_LANGUAGES) {
    setLink('alternate', localeUrl(path, code), code)
  }
  // 默认语言版本作为未指定语言时的兜底
  setLink('alternate', `${SITE_URL}${path}`, 'x-default')
}

export type SeoInput = {
  /** 当前路由路径（不含查询串与语言参数） */
  path: string
  /** 当前语言代码（如 en-US） */
  language: string
  /** 文档标题（已按语言取好） */
  title: string
  /** 页面描述（已按语言取好） */
  description: string
  /** 是否禁止收录（私有页 / 应用内页为 true） */
  noindex?: boolean
}

/** 写入当前页的标题、描述、canonical、hreflang、OG / Twitter 卡片与 robots */
export function applySeo({ path, language, title, description, noindex }: SeoInput): void {
  document.title = title
  setMeta('name', 'description', description)
  setMeta('name', 'robots', noindex ? 'noindex, nofollow' : 'index, follow')

  setMeta('property', 'og:type', 'website')
  setMeta('property', 'og:site_name', 'Dream Diary')
  setMeta('property', 'og:title', title)
  setMeta('property', 'og:description', description)
  setMeta('property', 'og:url', localeUrl(path, language))
  setMeta('property', 'og:image', DEFAULT_OG_IMAGE)
  setMeta('property', 'og:locale', language.replace('-', '_'))

  setMeta('name', 'twitter:card', 'summary')
  setMeta('name', 'twitter:title', title)
  setMeta('name', 'twitter:description', description)
  setMeta('name', 'twitter:image', DEFAULT_OG_IMAGE)

  if (noindex) {
    // 私有页：移除 canonical 与语言关系，避免与公开页产生错误关联
    document.head.querySelector('link[rel="canonical"]')?.remove()
    clearAlternates()
  } else {
    applyAlternates(path, language)
  }
}

/** 页面级结构化数据（如内容页的 FAQPage）；传 undefined 即移除 */
export function applyJsonLd(data?: Record<string, unknown>): void {
  const existing = document.getElementById('page-jsonld')
  if (!data) {
    existing?.remove()
    return
  }
  const script = (existing as HTMLScriptElement | null) ?? document.createElement('script')
  script.id = 'page-jsonld'
  script.setAttribute('type', 'application/ld+json')
  script.textContent = JSON.stringify(data)
  if (!existing) document.head.appendChild(script)
}

/**
 * 路由级 SEO 管理者：随路由与语言变化刷新元信息。
 * 由 App 顶层渲染（须位于 Router 之内）。
 */
export function SeoManager(): null {
  const { pathname } = useLocation()
  const { t, i18n: instance } = useTranslation()
  const language = instance.language

  useEffect(() => {
    const key = publicRouteKey(pathname)
    if (key) {
      applySeo({
        path: pathname,
        language,
        title: t(`seo.pages.${key}.title`),
        description: t(`seo.pages.${key}.description`),
      })
      return
    }
    // 非公开路由：应用内页面与登录流程不进索引
    applySeo({
      path: pathname,
      language,
      title: t('app.title'),
      description: t('app.tagline'),
      noindex: true,
    })
  }, [pathname, language, t])

  return null
}
