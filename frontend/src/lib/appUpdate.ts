/**
 * 线上新版本探测：服务器重新打包部署后，已打开的页面无从知晓（SW 对静态资产
 * cache-first，sw.js 未变也不触发浏览器更新事件）。本模块定时（且回到前台时）
 * 拉取 /version.json 与构建时注入的 __BUILD_ID__ 比对，不一致即置 hasUpdate
 * 供提示条展示，用户确认后整页刷新。
 *
 * 兼容性：version.json 由构建生成；探测失败（旧版产物无此文件 / 离线）一律静默。
 * SW 兼容：/version.json 在 SW 直连清单中，且请求带时间戳 query，旧版 SW 的
 * cache-first 也不会命中缓存。
 */
import { useEffect, useState } from 'react'

/** 定时探测间隔（前台挂机场景，5 分钟足够及时） */
const CHECK_INTERVAL_MS = 5 * 60_000
/** 回到前台触发的最小间隔，避免频繁切 tab 重复请求 */
const VISIBILITY_THROTTLE_MS = 30_000

export function useAppUpdate(): boolean {
  const [hasUpdate, setHasUpdate] = useState(false)

  useEffect(() => {
    // 仅生产环境探测（dev 有 HMR，无此需求）
    if (!import.meta.env.PROD) return

    let stopped = false
    let lastCheck = 0

    const check = async () => {
      if (stopped) return
      lastCheck = Date.now()
      try {
        const resp = await fetch(`/version.json?t=${Date.now()}`, { cache: 'no-store' })
        if (!resp.ok) return // 404 = 服务器还是旧版产物，未含 version.json，静默
        const data = (await resp.json()) as { buildId?: string }
        if (data.buildId && data.buildId !== __BUILD_ID__) {
          setHasUpdate(true)
          stopped = true // 提示已出，停止后续探测
        }
      } catch {
        /* 离线或网络异常：静默 */
      }
    }

    void check()
    const timer = window.setInterval(() => void check(), CHECK_INTERVAL_MS)
    const onVisible = () => {
      if (
        document.visibilityState === 'visible' &&
        !stopped &&
        Date.now() - lastCheck > VISIBILITY_THROTTLE_MS
      ) {
        void check()
      }
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      stopped = true
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [])

  return hasUpdate
}
