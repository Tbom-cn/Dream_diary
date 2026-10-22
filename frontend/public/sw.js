/**
 * Dream Diary Service Worker（里程碑 10 PWA）。
 *
 * 策略（保守优先，避免污染动态数据）：
 * - 仅拦截同源 GET；/api/、/admin、/s/、/static/、/verify-email、/version.json 一律直连
 *   （动态、后端页面、新版本探测文件）；
 * - 页面导航（navigate）：network-first，失败回退缓存的 '/'（SPA fallback 由 Caddy 负责）；
 * - 同源静态资产（js/css/图标/manifest）：cache-first，后台更新缓存（stale-while-revalidate 简化版）；
 * - 版本号 CACHE 升级（v2…）即可淘汰全部旧缓存。
 */
const CACHE = 'dream-diary-v2'
const PRECACHE = ['/', '/manifest.webmanifest', '/icon-192x192.png', '/icon-512x512.png']

// 不缓存的路径前缀（动态数据 / 后端渲染页 / 新版本探测）
const BYPASS_PREFIXES = ['/api/', '/admin', '/s/', '/static/', '/verify-email', '/version.json']

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return

  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  if (BYPASS_PREFIXES.some((p) => url.pathname.startsWith(p))) return

  // 页面导航：network-first，失败回退缓存的 '/'
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((resp) => {
          const copy = resp.clone()
          caches.open(CACHE).then((cache) => cache.put('/', copy))
          return resp
        })
        .catch(() => caches.match('/').then((cached) => cached || Response.error()))
    )
    return
  }

  // 静态资产：cache-first + 后台刷新
  event.respondWith(
    caches.match(req).then((cached) => {
      const network = fetch(req)
        .then((resp) => {
          if (resp.ok) {
            const copy = resp.clone()
            caches.open(CACHE).then((cache) => cache.put(req, copy))
          }
          return resp
        })
        .catch(() => cached)
      return cached || network
    })
  )
})
