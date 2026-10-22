/**
 * PWA 安装引导（A2HS，Add to Home Screen）：把本站装成桌面 / 主屏幕上的独立应用图标。
 *
 * 底座能力（manifest + Service Worker + 图标）由「里程碑 10」提供，本模块只解决
 * "让用户知道并能一键安装" 这一环。分平台策略：
 * - Chromium 系（桌面 Chrome / Edge、Android Chrome）：监听 beforeinstallprompt，暂存事件，
 *   由用户点击时再调用 prompt()，唤起浏览器原生安装弹窗；事件被消费后即失效，需清空。
 * - 手动指引型内核（不提供可用的原生安装弹窗）：不展示安装按钮，改为文案指引——
 *   · iOS Safari：不派发 beforeinstallprompt，走「分享 → 添加到主屏幕」；
 *   · 鸿蒙 / 华为浏览器（ArkWeb）：会派发 beforeinstallprompt，但 prompt() 唤不起安装弹窗
 *     （点了没反应），只能走浏览器菜单「添加到桌面」，故直接给菜单指引。
 * - 已安装（standalone 显示模式，或 iOS 的 navigator.standalone）：不再提示。
 * - 用户关闭后写入 localStorage，RETRY_AFTER_MS 内不再打扰。
 */
import { useCallback, useEffect, useState } from 'react'

/** beforeinstallprompt 尚未进入 TS DOM 标准库，这里按需声明最小可用形状 */
interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

/** 手动安装指引类型：ios=分享菜单；menu=浏览器菜单「添加到桌面」 */
export type ManualInstallKind = 'ios' | 'menu'

/** 关闭后的静默期：到期再次展示，避免一次性拒绝后永久失去安装入口 */
const RETRY_AFTER_MS = 7 * 24 * 60 * 60 * 1000
const DISMISS_STORAGE_KEY = 'dream-diary-install-dismissed-at'

/** 是否已作为独立应用运行（安装态）：桌面用 display-mode，iOS 用 navigator.standalone */
function detectStandalone(): boolean {
  const displayMode = window.matchMedia?.('(display-mode: standalone)')?.matches ?? false
  const iosStandalone =
    (window.navigator as Navigator & { standalone?: boolean }).standalone === true
  return displayMode || iosStandalone
}

/**
 * 判断是否需要手动安装指引（返回 null 表示可尝试原生安装弹窗）。
 * - iOS：仅 Safari 支持「添加到主屏幕」，其上的 Chrome / Firefox / Edge 等第三方浏览器不支持，故排除。
 * - 鸿蒙：ArkWeb 内核（HarmonyOS NEXT 自带浏览器）与华为浏览器会派发 beforeinstallprompt
 *   但 prompt() 无法唤起安装弹窗，必须走菜单。识别依据为华为官方建议的 UA 字段 OpenHarmony，
 *   并兼容 HarmonyOS / HuaweiBrowser 标识。
 */
function detectManualInstall(): ManualInstallKind | null {
  const ua = window.navigator.userAgent

  const isIOSDevice =
    /iPhone|iPad|iPod/.test(ua) ||
    // iPadOS 13+ 的桌面版 UA 会伪装成 Mac，用触摸点数区分
    (/Macintosh/.test(ua) && window.navigator.maxTouchPoints > 1)
  const isIOSThirdPartyBrowser = /CriOS|FxiOS|EdgiOS|OPiOS/.test(ua)
  if (isIOSDevice && !isIOSThirdPartyBrowser) return 'ios'

  if (/OpenHarmony|HarmonyOS|HuaweiBrowser/i.test(ua)) return 'menu'

  return null
}

/** 读取关闭状态：未关闭或已过静默期返回 false */
function readDismissed(): boolean {
  try {
    const raw = localStorage.getItem(DISMISS_STORAGE_KEY)
    if (!raw) return false
    const dismissedAt = Number(raw)
    return Number.isFinite(dismissedAt) && Date.now() - dismissedAt < RETRY_AFTER_MS
  } catch {
    /* localStorage 不可用（隐私模式等）：按未关闭处理 */
    return false
  }
}

export interface InstallPromptState {
  /** 是否展示安装引导 */
  visible: boolean
  /** 可唤起浏览器原生安装弹窗（Chromium 系） */
  canPromptInstall: boolean
  /** 手动指引类型（无原生弹窗的内核），null 表示走原生弹窗 */
  manualKind: ManualInstallKind | null
  /** 唤起原生安装弹窗 */
  promptInstall: () => Promise<void>
  /** 用户关闭引导（写入静默期） */
  dismiss: () => void
}

export function useInstallPrompt(): InstallPromptState {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null)
  const [installed, setInstalled] = useState(detectStandalone)
  const [dismissed, setDismissed] = useState(readDismissed)
  const [detectedManualKind] = useState(detectManualInstall)
  /** 原生弹窗调用失败的降级标记：落到菜单指引，避免用户点了没反应 */
  const [promptFailed, setPromptFailed] = useState(false)

  useEffect(() => {
    const onBeforeInstallPrompt = (event: Event) => {
      // 手动指引型内核保留浏览器自带的安装入口（其弹窗虽弱但聊胜于无），
      // 仅在我们自己接管安装入口时才阻止默认迷你安装条
      if (detectedManualKind) return
      event.preventDefault()
      setDeferredPrompt(event as BeforeInstallPromptEvent)
    }
    const onInstalled = () => {
      setInstalled(true)
      setDeferredPrompt(null)
    }

    // 安装完成、或用户从独立窗口改回浏览器标签时，同步安装态
    const media = window.matchMedia?.('(display-mode: standalone)')
    const onDisplayModeChange = () => setInstalled(detectStandalone())

    window.addEventListener('beforeinstallprompt', onBeforeInstallPrompt)
    window.addEventListener('appinstalled', onInstalled)
    media?.addEventListener?.('change', onDisplayModeChange)

    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstallPrompt)
      window.removeEventListener('appinstalled', onInstalled)
      media?.removeEventListener?.('change', onDisplayModeChange)
    }
    // detectedManualKind 为挂载时一次性检测结果，不会变化
  }, [detectedManualKind])

  const promptInstall = useCallback(async () => {
    if (!deferredPrompt) return
    try {
      await deferredPrompt.prompt()
      const { outcome } = await deferredPrompt.userChoice
      if (outcome === 'accepted') setInstalled(true)
    } catch {
      // 个别内核对 prompt() 支持不完整：降级为菜单指引
      setPromptFailed(true)
    } finally {
      // beforeinstallprompt 事件只能消费一次，无论结果都需清空
      setDeferredPrompt(null)
    }
  }, [deferredPrompt])

  const dismiss = useCallback(() => {
    setDismissed(true)
    try {
      localStorage.setItem(DISMISS_STORAGE_KEY, String(Date.now()))
    } catch {
      /* 持久化失败不影响本次关闭 */
    }
  }, [])

  const manualKind = detectedManualKind ?? (promptFailed ? 'menu' : null)
  const canPromptInstall = deferredPrompt !== null && detectedManualKind === null && !promptFailed
  const visible = !installed && !dismissed && (canPromptInstall || manualKind !== null)

  return {
    visible,
    canPromptInstall,
    manualKind,
    promptInstall,
    dismiss,
  }
}
