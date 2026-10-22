/**
 * 路由表：Layout 作为父路由（含 header/footer），
 * /app、/app/record 为受保护路由，未知路径重定向回首页。
 */
import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from '@/components/Layout'
import ProtectedRoute from '@/components/ProtectedRoute'
import UpdateBanner from '@/components/UpdateBanner'
import InstallPrompt from '@/components/InstallPrompt'
import { useAppUpdate } from '@/lib/appUpdate'
import { SeoManager } from '@/lib/seo'
import Landing from '@/pages/Landing'
import Register from '@/pages/Register'
import Login from '@/pages/Login'
import VerifyEmail from '@/pages/VerifyEmail'
import Dashboard from '@/pages/app/Dashboard'
import Record from '@/pages/app/Record'
import Analysis from '@/pages/app/Analysis'
import Community from '@/pages/app/Community'
import Legal from '@/pages/Legal'
import HowItWorks from '@/pages/HowItWorks'

export default function App() {
  const hasUpdate = useAppUpdate()
  return (
    <>
      {/* 线上新版本提示条（探测到服务器重新部署后引导用户刷新） */}
      <UpdateBanner show={hasUpdate} />
      {/* PWA 安装引导条（未安装时引导装成桌面 / 主屏幕应用；与上者互斥避免重叠） */}
      <InstallPrompt suppressed={hasUpdate} />
      {/* 路由级 SEO：公开页写入可收录元信息，应用内页一律 noindex */}
      <SeoManager />
      <Routes>
      <Route element={<Layout />}>
        <Route index element={<Landing />} />
        <Route path="register" element={<Register />} />
        <Route path="login" element={<Login />} />
        <Route path="verify-email" element={<VerifyEmail />} />
        {/* 法律文档：用户服务协议与隐私政策（公开可访问） */}
        <Route path="terms" element={<Legal kind="terms" />} />
        <Route path="privacy" element={<Legal kind="privacy" />} />
        {/* 公开介绍页：语义记忆机制（「记录越久，越懂你」） */}
        <Route path="how-it-works" element={<HowItWorks />} />
        <Route
          path="app"
          element={
            <ProtectedRoute>
              <Dashboard />
            </ProtectedRoute>
          }
        />
        {/* 记录向导：同样受保护，?entry=manual|voice 决定入口来源 */}
        <Route
          path="app/record"
          element={
            <ProtectedRoute>
              <Record />
            </ProtectedRoute>
          }
        />
        {/* 梦境解读（里程碑 6）：自动发起 + 轮询 + 双轨渲染 */}
        <Route
          path="app/dreams/:dreamId/analysis"
          element={
            <ProtectedRoute>
              <Analysis />
            </ProtectedRoute>
          }
        />
        {/* 梦境社区（里程碑 7）：信息流 + 互动 + 评论 + 举报 + 设置 */}
        <Route
          path="app/community"
          element={
            <ProtectedRoute>
              <Community />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
      </Routes>
    </>
  )
}
