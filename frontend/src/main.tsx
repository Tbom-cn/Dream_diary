/**
 * 应用入口：
 * - i18n 必须在渲染前初始化；
 * - tracking 模块加载即注册 pagehide 兜底上报；
 * - React Query 提供服务端状态管理（后续里程碑使用）；
 * - 文档标题与 SEO 元信息由 App 内的 SeoManager 按路由接管（见 src/lib/seo.ts）。
 */
import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import './i18n'
import '@/lib/tracking'
import { resolveInitialTheme, applyTheme } from '@/stores/theme'
import App from './App'
import './index.css'

// 在 React 渲染前同步应用持久化主题，避免 FOUC（闪烁）
applyTheme(resolveInitialTheme())

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
)

// PWA：生产环境注册 Service Worker（里程碑 10；dev 不注册避免 HMR 缓存干扰）
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      /* 注册失败静默降级：应用仍按普通 Web 应用运行 */
    })
  })
}
