/**
 * 分享弹窗（里程碑 8）：为梦境生成公开分享链接并提供复制 / 多渠道分享。
 * 链接指向公开落地页 /s/{token}（只露模糊摘要与情绪，正文永不出现）。
 * POST /share 幂等（同梦境复用同一 token）：打开时以 copy_link 建卡；
 * 点击任一分享渠道时以 social 渠道再次上报（分享率归因）。
 *
 * 渠道分三类：
 * - 有 Web 分享入口的平台（X / Facebook / LinkedIn / WhatsApp / Telegram /
 *   邮件 / 微博 / LINE / Pinterest）→ 直接打开分享跳转链接；
 * - Reddit：新号直接发外链帖会被平台风控自动移除（Removed by Reddit），
 *   改为引导「原生图片帖 + 链接放第一条评论」：复制链接 + 打开文字帖发帖页；
 * - 无 Web 分享入口、仅支持 App 内分享的平台（微信朋友圈 / 小红书 / 抖音）
 *   → 复制链接并提示用户到 App 内粘贴（移动端亦可用「更多选项」调起系统分享面板）。
 */
import { useEffect, useRef, useState, type ComponentType, type SVGProps } from 'react'
import { useTranslation } from 'react-i18next'
import { createShareCard } from '@/lib/api'
import { useThemeStore } from '@/stores/theme'
import type { Dream, ShareCard } from '@/types'
import {
  // 微信朋友圈 / 小红书 / 抖音暂不展示，恢复时与下方 SHARE_TARGETS 一并取消注释
  // DouyinIcon,
  EllipsisIcon,
  FacebookIcon,
  LineIcon,
  LinkedInIcon,
  PinterestIcon,
  RedditIcon,
  TelegramIcon,
  // WeChatIcon,
  WeiboIcon,
  WhatsAppIcon,
  XIcon,
  // XiaohongshuIcon,
} from './shareIcons'

/** 复制成功提示的自动消失时长（ms） */
const COPIED_RESET_MS = 2000
/** App 内分享引导提示的自动消失时长（ms） */
const HINT_RESET_MS = 4000
/** Reddit 图片帖引导提示的自动消失时长（ms，步骤较多，停留久一些） */
const HINT_GUIDE_MS = 10000

/**
 * 分享渠道定义。
 * buildUrl 接收「已 URL 编码」的文案 / 链接 / 卡片图，返回分享跳转地址；
 * 缺省 buildUrl 表示该平台无 Web 分享入口（仅 App 内分享），改为复制链接引导。
 */
interface ShareTarget {
  id: string
  labelKey: string
  /** 品牌图标组件（单色 currentColor，由 color 着色） */
  Icon: ComponentType<SVGProps<SVGSVGElement>>
  /** 品牌色 */
  color: string
  buildUrl?: (text: string, url: string, image: string) => string
  /**
   * 图片帖引导（Reddit）：buildUrl 指向「文字帖发帖页」且不预填外链，
   * 点击时额外复制链接并提示用户上传卡片图发图片帖、链接放第一条评论。
   * 新号直接发外链帖会被 Reddit 风控自动移除（Removed by Reddit）。
   */
  imagePostGuide?: boolean
}

const SHARE_TARGETS: ShareTarget[] = [
  {
    id: 'x',
    labelKey: 'share.shareX',
    Icon: XIcon,
    color: '#000000',
    buildUrl: (text, url) => `https://twitter.com/intent/tweet?text=${text}&url=${url}`,
  },
  {
    id: 'facebook',
    labelKey: 'share.shareFacebook',
    Icon: FacebookIcon,
    color: '#1877f2',
    buildUrl: (_text, url) => `https://www.facebook.com/sharer/sharer.php?u=${url}`,
  },
  {
    id: 'linkedin',
    labelKey: 'share.shareLinkedIn',
    Icon: LinkedInIcon,
    color: '#0a66c2',
    buildUrl: (_text, url) => `https://www.linkedin.com/sharing/share-offsite/?url=${url}`,
  },
  {
    id: 'reddit',
    labelKey: 'share.shareReddit',
    Icon: RedditIcon,
    color: '#ff4500',
    // 文字帖（selftext）发帖页，标题预填、正文留空：不把外链塞进帖子本身，
    // 链接由用户按引导放到第一条评论，避开 Reddit 对外链帖的风控
    buildUrl: (text) => `https://www.reddit.com/submit?selftext=true&title=${text}`,
    imagePostGuide: true,
  },
  {
    id: 'whatsapp',
    labelKey: 'share.shareWhatsApp',
    Icon: WhatsAppIcon,
    color: '#25d366',
    buildUrl: (text, url) => `https://wa.me/?text=${text}%20${url}`,
  },
  {
    id: 'telegram',
    labelKey: 'share.shareTelegram',
    Icon: TelegramIcon,
    color: '#26a5e4',
    buildUrl: (text, url) => `https://t.me/share/url?url=${url}&text=${text}`,
  },
  {
    id: 'weibo',
    labelKey: 'share.shareWeibo',
    Icon: WeiboIcon,
    color: '#e6162d',
    buildUrl: (text, url) => `https://service.weibo.com/share/share.php?url=${url}&title=${text}`,
  },
  {
    id: 'line',
    labelKey: 'share.shareLine',
    Icon: LineIcon,
    color: '#00c300',
    buildUrl: (text, url) => `https://line.me/R/msg/text/?${text}%20${url}`,
  },
  {
    id: 'pinterest',
    labelKey: 'share.sharePinterest',
    Icon: PinterestIcon,
    color: '#e60023',
    buildUrl: (text, url, image) =>
      `https://pinterest.com/pin/create/button/?url=${url}&media=${image}&description=${text}`,
  },
  // 微信朋友圈 / 小红书 / 抖音无 Web 分享入口（仅 App 内分享），暂不展示；
  // 恢复时与上方 import 一并取消注释即可。
  // { id: 'wechat_moments', labelKey: 'share.shareWechatMoments', Icon: WeChatIcon, color: '#07c160' },
  // { id: 'xiaohongshu', labelKey: 'share.shareXiaohongshu', Icon: XiaohongshuIcon, color: '#ff2442' },
  // { id: 'douyin', labelKey: 'share.shareDouyin', Icon: DouyinIcon, color: '#000000' },
]

export default function ShareModal({
  dream,
  onClose,
}: {
  dream: Dream
  onClose: () => void
}) {
  const { t } = useTranslation()
  const theme = useThemeStore((s) => s.theme)
  const [card, setCard] = useState<ShareCard | null>(null)
  const [errorKey, setErrorKey] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [hint, setHint] = useState<string | null>(null)
  const copiedTimer = useRef<number | null>(null)
  const hintTimer = useRef<number | null>(null)

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current)
      if (hintTimer.current !== null) window.clearTimeout(hintTimer.current)
    }
  }, [onClose])

  // 打开即建卡（copy_link 渠道）；403（高风险/下架）单独提示
  useEffect(() => {
    let cancelled = false
    setCard(null)
    setErrorKey(null)
    setCopied(false)
    setHint(null)
    createShareCard(dream.id, 'copy_link', theme)
      .then((result) => {
        if (!cancelled) setCard(result)
      })
      .catch((err: { status?: number }) => {
        if (!cancelled) setErrorKey(err.status === 403 ? 'share.notAllowed' : 'share.error')
      })
    return () => {
      cancelled = true
    }
  }, [dream.id])

  const markCopied = () => {
    setCopied(true)
    if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current)
    copiedTimer.current = window.setTimeout(() => setCopied(false), COPIED_RESET_MS)
  }

  const showHint = (message: string, duration = HINT_RESET_MS) => {
    setHint(message)
    if (hintTimer.current !== null) window.clearTimeout(hintTimer.current)
    hintTimer.current = window.setTimeout(() => setHint(null), duration)
  }

  /** 复制分享链接；优先 Clipboard API，回退 execCommand（兼容非安全上下文，不弹窗）。返回是否复制成功 */
  const copyShareUrl = async (): Promise<boolean> => {
    if (!card) return false
    try {
      await navigator.clipboard.writeText(card.share_url)
      return true
    } catch {
      // 非安全上下文（如 dev 环境 HTTP）回退到 execCommand，不弹窗
      try {
        const ta = document.createElement('textarea')
        ta.value = card.share_url
        ta.style.position = 'fixed'
        ta.style.left = '-9999px'
        document.body.appendChild(ta)
        ta.select()
        const ok = document.execCommand('copy')
        document.body.removeChild(ta)
        return ok
      } catch {
        return false
      }
    }
  }

  const handleCopy = async () => {
    if (await copyShareUrl()) markCopied()
  }

  /** 分享到指定渠道：先以 social 渠道上报（分享率归因），再跳转或复制引导 */
  const handleShareTarget = async (target: ShareTarget) => {
    if (!card) return
    try {
      await createShareCard(dream.id, 'social', theme)
    } catch {
      /* 渠道上报失败不阻塞分享动作本身 */
    }

    const text = encodeURIComponent(t('share.xText'))
    const url = encodeURIComponent(card.share_url)
    const image = encodeURIComponent(card.image_url)

    if (!target.buildUrl) {
      // 无 Web 分享入口：复制链接并提示到 App 内粘贴
      if (await copyShareUrl()) markCopied()
      showHint(t('share.appOnlyHint', { app: t(target.labelKey) }))
      return
    }

    // 图片帖引导（Reddit）：链接先复制好（不 await，避免占用 transient activation
    // 导致下面的 window.open 被拦截），用户发完图片帖可直接粘到第一条评论
    if (target.imagePostGuide) {
      showHint(t('share.redditImageHint'), HINT_GUIDE_MS)
      void copyShareUrl().then((ok) => {
        if (ok) markCopied()
      })
    }

    const href = target.buildUrl(text, url, image)
    if (href.startsWith('mailto:')) {
      window.location.href = href
    } else {
      window.open(href, '_blank', 'noopener')
    }
  }

  /** 系统原生分享（移动端 Web Share API，可覆盖微信 / 小红书 / 抖音等已装 App） */
  const handleNativeShare = async () => {
    if (!card || !navigator.share) return
    try {
      await createShareCard(dream.id, 'social', theme)
    } catch {
      /* 同上：上报失败不阻塞 */
    }
    try {
      await navigator.share({ title: dream.title ?? t('share.title'), url: card.share_url })
    } catch {
      /* 用户取消分享 */
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label={t('share.title')}
    >
      <button
        type="button"
        aria-label="Close"
        onClick={onClose}
        className="absolute inset-0 bg-black/50"
      />
      <div className="relative w-full max-w-lg card bg-white p-4 sm:p-6 max-h-[85vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-4 mb-1">
          <h2 className="text-lg font-semibold text-ink">{t('share.title')}</h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-11 w-11 -mr-3 -mt-2 items-center justify-center text-xl leading-none text-ink-light hover:text-ink"
            aria-label={t('share.close')}
          >
            ×
          </button>
        </div>
        <p className="text-sm text-ink-light mb-4">{t('share.subtitle')}</p>

        {errorKey && <p className="text-sm text-error-dark">{t(errorKey)}</p>}

        {!card && !errorKey && (
          <p className="py-6 text-center text-ink-light">{t('share.loading')}</p>
        )}

        {card && (
          <>
            {/* 公开链接 + 复制 */}
            <label className="block text-xs font-medium text-ink-light mb-1" htmlFor="share-link">
              {t('share.linkLabel')}
            </label>
            <div className="flex flex-col gap-2 mb-4 sm:flex-row">
              <input
                id="share-link"
                type="text"
                readOnly
                value={card.share_url}
                onFocus={(e) => e.target.select()}
                className="input-field flex-1 text-base sm:text-sm"
              />
              <button type="button" onClick={() => void handleCopy()} className="btn btn-primary shrink-0 w-full sm:w-auto">
                {copied ? t('share.copied') : t('share.copy')}
              </button>
            </div>

            {/* 卡片预览（1200×630 OG 图）：点击在新标签页打开原图，便于保存后原生发帖 */}
            <div className="mb-4">
              <p className="text-xs font-medium text-ink-light mb-1">{t('share.preview')}</p>
              <a
                href={card.image_url}
                target="_blank"
                rel="noopener noreferrer"
                className="block"
              >
                <img
                  src={card.image_url}
                  alt={t('share.preview')}
                  className="w-full rounded-lg border border-surface-dark cursor-zoom-in"
                />
              </a>
            </div>

            {/* 各渠道分享：品牌图标 + 名称；末位为系统原生分享（更多选项） */}
            <p className="text-xs font-medium text-ink-light mb-2">{t('share.shareTo')}</p>
            <div className="grid grid-cols-4 gap-1 sm:grid-cols-5">
              {SHARE_TARGETS.map((target) => (
                <button
                  key={target.id}
                  type="button"
                  title={t(target.labelKey)}
                  onClick={() => void handleShareTarget(target)}
                  className="group flex flex-col items-center gap-1.5 rounded p-1.5 transition-colors hover:bg-surface-light"
                >
                  <span
                    className="flex h-11 w-11 items-center justify-center rounded-full border border-surface-dark bg-white transition-transform group-hover:-translate-y-0.5"
                    style={{ color: target.color }}
                  >
                    <target.Icon className="h-5 w-5" />
                  </span>
                  <span className="text-center text-[11px] leading-tight text-ink-light">
                    {t(target.labelKey)}
                  </span>
                </button>
              ))}

              {/* 系统原生分享（移动端 Web Share API），仅在支持时作为最后一项展示 */}
              {typeof navigator.share === 'function' && (
                <button
                  type="button"
                  title={t('share.nativeShare')}
                  onClick={() => void handleNativeShare()}
                  className="group flex flex-col items-center gap-1.5 rounded p-1.5 transition-colors hover:bg-surface-light"
                >
                  <span className="flex h-11 w-11 items-center justify-center rounded-full border border-surface-dark bg-white text-primary transition-transform group-hover:-translate-y-0.5">
                    <EllipsisIcon className="h-5 w-5" />
                  </span>
                  <span className="text-center text-[11px] leading-tight text-ink-light">
                    {t('share.nativeShare')}
                  </span>
                </button>
              )}
            </div>

            {hint && <p className="mt-3 text-xs text-ink-light">{hint}</p>}
          </>
        )}
      </div>
    </div>
  )
}
