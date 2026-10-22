/**
 * 法律文档（用户服务协议 / 隐私政策）的类型与常量。
 *
 * 正文以数据形式存放于 terms.ts 与 privacy.ts，按语言分组；
 * 页面组件 pages/Legal.tsx 依据当前界面语言选取对应版本渲染。
 */

/** 正文块：普通段落或无序列表 */
export type LegalBlock =
  | { type: 'p'; text: string }
  | { type: 'ul'; items: string[] }

/** 一个带标题的章节（编号由渲染组件自动生成） */
export interface LegalSection {
  heading: string
  blocks: LegalBlock[]
}

/** 一份文档在某一语言下的完整内容 */
export interface LegalDoc {
  title: string
  /** 最后更新日期，展示用（YYYY-MM-DD） */
  updatedAt: string
  /** 开篇摘要 */
  summary: string
  sections: LegalSection[]
}

export type LegalKind = 'terms' | 'privacy'

/** 与 i18n 的语言代码保持一致 */
export type LegalLanguage = 'en-US' | 'zh-CN' | 'ja-JP'

export type LegalDocSet = Record<LegalLanguage, LegalDoc>

/** 联系邮箱：注册页、邮箱验证与发信都使用同一地址 */
export const LEGAL_CONTACT_EMAIL = 'admin@colorisland.net'

/** 站点正式地址 */
export const LEGAL_SITE_URL = 'https://dream.colorisland.net'
