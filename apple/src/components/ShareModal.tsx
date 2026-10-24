/**
 * 分享弹窗：为梦境生成公开分享链接并提供复制 / 卡片预览 / 多渠道分享。
 *
 * 对齐 Web 端 ShareModal：
 * - 打开时以 copy_link 渠道建卡（POST /share 幂等，同梦境复用同一 token）；
 * - 点击任一分享渠道时以 social 渠道再次上报（分享率归因），再打开对应分享跳转链接；
 * - Reddit：新号直接发外链帖会被平台风控自动移除，改为「复制链接 + 打开文字帖 + 引导
 *   上传卡片图发图片帖、链接放第一条评论」；
 * - 末尾提供系统原生分享（RN Share 面板，可覆盖已安装 App）。
 *
 * 分享链接指向公开落地页 /s/{token}，只露模糊摘要与情绪，正文永不出现。
 */
import { useEffect, useRef, useState } from 'react'
import {
  View, Text, Modal, ScrollView, TouchableOpacity, StyleSheet,
  ActivityIndicator, Image, Share, Linking, Pressable,
} from 'react-native'
import type { ComponentProps } from 'react'
import { FontAwesome5 } from '@expo/vector-icons'
import * as Clipboard from 'expo-clipboard'
import { useTranslation } from 'react-i18next'
import { shareApi } from '@/api/stats'
import type { Dream, ShareCard } from '@/types'

type FontAwesome5Name = ComponentProps<typeof FontAwesome5>['name']

/** 复制成功提示的自动消失时长（ms） */
const COPIED_RESET_MS = 2000
/** Reddit 图片帖引导提示的自动消失时长（ms，步骤较多，停留久一些） */
const HINT_GUIDE_MS = 10000

interface ShareTarget {
  id: string
  labelKey: string
  /** 品牌图标名（FontAwesome5 品牌图标） */
  icon: FontAwesome5Name
  /** 品牌色 */
  color: string
  /** 分享跳转链接构造（文案 / 链接 / 卡片图均已 URL 编码） */
  buildUrl: (text: string, url: string, image: string) => string
  /** 图片帖引导（Reddit）：额外复制链接并提示发图片帖 */
  imagePostGuide?: boolean
}

const SHARE_TARGETS: ShareTarget[] = [
  {
    id: 'x',
    labelKey: 'share.shareX',
    icon: 'twitter',
    color: '#000000',
    buildUrl: (text, url) => `https://twitter.com/intent/tweet?text=${text}&url=${url}`,
  },
  {
    id: 'facebook',
    labelKey: 'share.shareFacebook',
    icon: 'facebook-f',
    color: '#1877f2',
    buildUrl: (_text, url) => `https://www.facebook.com/sharer/sharer.php?u=${url}`,
  },
  {
    id: 'linkedin',
    labelKey: 'share.shareLinkedIn',
    icon: 'linkedin-in',
    color: '#0a66c2',
    buildUrl: (_text, url) => `https://www.linkedin.com/sharing/share-offsite/?url=${url}`,
  },
  {
    id: 'reddit',
    labelKey: 'share.shareReddit',
    icon: 'reddit-alien',
    color: '#ff4500',
    // 文字帖（selftext）发帖页，标题预填、正文留空，链接由用户按引导放到第一条评论
    buildUrl: (text) => `https://www.reddit.com/submit?selftext=true&title=${text}`,
    imagePostGuide: true,
  },
  {
    id: 'whatsapp',
    labelKey: 'share.shareWhatsApp',
    icon: 'whatsapp',
    color: '#25d366',
    buildUrl: (text, url) => `https://wa.me/?text=${text}%20${url}`,
  },
  {
    id: 'telegram',
    labelKey: 'share.shareTelegram',
    icon: 'telegram-plane',
    color: '#26a5e4',
    buildUrl: (text, url) => `https://t.me/share/url?url=${url}&text=${text}`,
  },
  {
    id: 'weibo',
    labelKey: 'share.shareWeibo',
    icon: 'weibo',
    color: '#e6162d',
    buildUrl: (text, url) => `https://service.weibo.com/share/share.php?url=${url}&title=${text}`,
  },
  {
    id: 'line',
    labelKey: 'share.shareLine',
    icon: 'line',
    color: '#00c300',
    buildUrl: (text, url) => `https://line.me/R/msg/text/?${text}%20${url}`,
  },
  {
    id: 'pinterest',
    labelKey: 'share.sharePinterest',
    icon: 'pinterest-p',
    color: '#e60023',
    buildUrl: (text, url, image) =>
      `https://pinterest.com/pin/create/button/?url=${url}&media=${image}&description=${text}`,
  },
]

export default function ShareModal({
  dream,
  visible,
  onClose,
}: {
  dream: Dream | null
  visible: boolean
  onClose: () => void
}) {
  const { t, i18n } = useTranslation()
  const [card, setCard] = useState<ShareCard | null>(null)
  const [errorKey, setErrorKey] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [hint, setHint] = useState<string | null>(null)
  const copiedTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const hintTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const lang = i18n.language ?? 'zh-CN'

  // 打开即建卡（copy_link 渠道）；403（高风险/下架）单独提示
  useEffect(() => {
    if (!visible || !dream) return
    let cancelled = false
    setCard(null)
    setErrorKey(null)
    setCopied(false)
    setHint(null)
    shareApi.create(dream.id, 'copy_link', undefined, lang)
      .then((result) => { if (!cancelled) setCard(result) })
      .catch((e: any) => {
        if (!cancelled) setErrorKey(e?.status === 403 ? 'share.notAllowed' : 'share.error')
      })
    return () => { cancelled = true }
  }, [visible, dream?.id, lang])

  // 卸载时清理定时器
  useEffect(() => () => {
    if (copiedTimer.current) clearTimeout(copiedTimer.current)
    if (hintTimer.current) clearTimeout(hintTimer.current)
  }, [])

  const markCopied = () => {
    setCopied(true)
    if (copiedTimer.current) clearTimeout(copiedTimer.current)
    copiedTimer.current = setTimeout(() => setCopied(false), COPIED_RESET_MS)
  }

  const showHint = (message: string, duration = HINT_GUIDE_MS) => {
    setHint(message)
    if (hintTimer.current) clearTimeout(hintTimer.current)
    hintTimer.current = setTimeout(() => setHint(null), duration)
  }

  /** 复制分享链接，返回是否成功 */
  const copyShareUrl = async (): Promise<boolean> => {
    if (!card) return false
    try {
      await Clipboard.setStringAsync(card.share_url)
      return true
    } catch {
      return false
    }
  }

  const handleCopy = async () => {
    if (await copyShareUrl()) markCopied()
  }

  /** 分享到指定渠道：先以 social 渠道上报（分享率归因），再跳转分享页 */
  const handleShareTarget = async (target: ShareTarget) => {
    if (!card || !dream) return
    try {
      await shareApi.create(dream.id, 'social', undefined, lang)
    } catch {
      /* 渠道上报失败不阻塞分享动作本身 */
    }

    const text = encodeURIComponent(t('share.xText'))
    const url = encodeURIComponent(card.share_url)
    const image = encodeURIComponent(card.image_url)

    // 图片帖引导（Reddit）：先复制链接，用户发完图片帖可直接粘到第一条评论
    if (target.imagePostGuide) {
      showHint(t('share.redditImageHint'))
      void copyShareUrl().then((ok) => { if (ok) markCopied() })
    }

    const href = target.buildUrl(text, url, image)
    try {
      await Linking.openURL(href)
    } catch {
      /* 渠道 App/浏览器不可用时不阻塞 */
    }
  }

  /** 系统原生分享（RN Share 面板） */
  const handleNativeShare = async () => {
    if (!card || !dream) return
    try {
      await shareApi.create(dream.id, 'social', undefined, lang)
    } catch {
      /* 上报失败不阻塞 */
    }
    try {
      await Share.share({
        title: dream.title ?? t('share.title'),
        message: card.share_url,
        url: card.share_url,
      })
    } catch {
      /* 用户取消分享 */
    }
  }

  return (
    <Modal
      visible={visible}
      transparent
      animationType="fade"
      onRequestClose={onClose}
    >
      <Pressable style={styles.backdrop} onPress={onClose}>
        <Pressable style={styles.sheet} onPress={() => {}}>
          <ScrollView contentContainerStyle={styles.sheetContent}>
            <View style={styles.headerRow}>
              <Text style={styles.title}>{t('share.title')}</Text>
              <TouchableOpacity style={styles.closeBtn} onPress={onClose} accessibilityLabel={t('share.close')}>
                <Text style={styles.closeIcon}>×</Text>
              </TouchableOpacity>
            </View>
            <Text style={styles.subtitle}>{t('share.subtitle')}</Text>

            {errorKey && <Text style={styles.errorText}>{t(errorKey)}</Text>}

            {!card && !errorKey && (
              <View style={styles.loadingBox}>
                <ActivityIndicator color="#8B5CF6" />
                <Text style={styles.loadingText}>{t('share.loading')}</Text>
              </View>
            )}

            {card && (
              <>
                {/* 公开链接 + 复制 */}
                <Text style={styles.fieldLabel}>{t('share.linkLabel')}</Text>
                <View style={styles.linkRow}>
                  <Text style={styles.linkText} numberOfLines={1} selectable>
                    {card.share_url}
                  </Text>
                  <TouchableOpacity style={styles.copyBtn} onPress={() => void handleCopy()}>
                    <Text style={styles.copyBtnText}>{copied ? t('share.copied') : t('share.copy')}</Text>
                  </TouchableOpacity>
                </View>

                {/* 卡片预览（1200×630 OG 图）：点击打开原图，便于保存后原生发帖 */}
                <Text style={styles.fieldLabel}>{t('share.preview')}</Text>
                <TouchableOpacity
                  style={styles.previewBox}
                  onPress={() => { Linking.openURL(card.image_url).catch(() => {}) }}
                >
                  <Image
                    source={{ uri: card.image_url }}
                    style={styles.previewImage}
                    resizeMode="cover"
                  />
                </TouchableOpacity>

                {/* 各渠道分享：品牌图标 + 名称；末位为系统原生分享 */}
                <Text style={styles.fieldLabel}>{t('share.shareTo')}</Text>
                <View style={styles.grid}>
                  {SHARE_TARGETS.map((target) => (
                    <TouchableOpacity
                      key={target.id}
                      style={styles.target}
                      onPress={() => void handleShareTarget(target)}
                    >
                      <View style={styles.targetIconWrap}>
                        <FontAwesome5 name={target.icon} size={20} color={target.color} brand />
                      </View>
                      <Text style={styles.targetLabel} numberOfLines={1}>{t(target.labelKey)}</Text>
                    </TouchableOpacity>
                  ))}

                  <TouchableOpacity style={styles.target} onPress={() => void handleNativeShare()}>
                    <View style={styles.targetIconWrap}>
                      <FontAwesome5 name="ellipsis-h" size={20} color="#8B5CF6" />
                    </View>
                    <Text style={styles.targetLabel} numberOfLines={1}>{t('share.nativeShare')}</Text>
                  </TouchableOpacity>
                </View>

                {hint && <Text style={styles.hintText}>{hint}</Text>}
              </>
            )}
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  )
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.6)',
    justifyContent: 'center', alignItems: 'center', padding: 16,
  },
  sheet: {
    width: '100%', maxHeight: '85%', backgroundColor: '#16213e',
    borderRadius: 16, borderWidth: 0.5, borderColor: '#2a2a4a',
  },
  sheetContent: { padding: 20 },
  headerRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' },
  title: { fontSize: 18, fontWeight: '600', color: '#e0e0ff', flex: 1 },
  closeBtn: { width: 36, height: 36, alignItems: 'center', justifyContent: 'center', marginTop: -4 },
  closeIcon: { fontSize: 26, lineHeight: 26, color: '#6b6b8b' },
  subtitle: { fontSize: 13, color: '#6b6b8b', marginTop: 4, marginBottom: 16, lineHeight: 19 },
  errorText: { fontSize: 13, color: '#EF4444', marginBottom: 12 },
  loadingBox: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10, paddingVertical: 24 },
  loadingText: { color: '#a0a0c0', fontSize: 13 },
  fieldLabel: { fontSize: 12, fontWeight: '600', color: '#6b6b8b', marginBottom: 6 },
  linkRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 16 },
  linkText: {
    flex: 1, fontSize: 13, color: '#d0d0e0', backgroundColor: '#1a1a2e',
    borderRadius: 10, paddingHorizontal: 12, paddingVertical: 12,
    borderWidth: 1, borderColor: '#2a2a4a',
  },
  copyBtn: {
    paddingHorizontal: 16, paddingVertical: 12, borderRadius: 10, backgroundColor: '#8B5CF6',
  },
  copyBtnText: { color: '#fff', fontSize: 14, fontWeight: '600' },
  previewBox: {
    borderRadius: 12, overflow: 'hidden', borderWidth: 1, borderColor: '#2a2a4a', marginBottom: 16,
  },
  previewImage: { width: '100%', aspectRatio: 1200 / 630, backgroundColor: '#1a1a2e' },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  target: { width: '25%', alignItems: 'center', paddingVertical: 8, gap: 6 },
  targetIconWrap: {
    width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center',
    backgroundColor: '#1a1a2e', borderWidth: 1, borderColor: '#2a2a4a',
  },
  targetLabel: { fontSize: 11, color: '#a0a0c0', textAlign: 'center' },
  hintText: { fontSize: 12, color: '#a0a0c0', marginTop: 12, lineHeight: 18 },
})
