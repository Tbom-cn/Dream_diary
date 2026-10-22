/**
 * 全局布局：header（logo + 导航 + 用户菜单）与 footer（品牌区 + 站点网络 + 版权行）。
 * 用户菜单整合：昵称编辑、主题切换、语言切换、登出。
 */
import { useState, useRef, useEffect } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '@/stores/auth'
import { authApi, updateDisplayName } from '@/lib/api'
import LanguageSwitcher from '@/components/LanguageSwitcher'
import ThemeSwitcher from '@/components/ThemeSwitcher'

/**
 * 其他站点。站点间互相导流时，在这里追加一行即可
 * （labelKey 为 i18n 键，需在 zh/en/ja 的 footer 下补上对应文案）。
 * 数组为空时，「其他站点」整列不渲染。
 */
const SIBLING_SITES: { labelKey: string; url: string }[] = [
  { labelKey: 'footer.network.sites.reelcube', url: 'https://reelcube.cn' },
]

export default function Layout() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)
  /** 用户下拉菜单开关 */
  const [userMenuOpen, setUserMenuOpen] = useState(false)

  const accessToken = useAuthStore((s) => s.accessToken)
  const refreshToken = useAuthStore((s) => s.refreshToken)
  const user = useAuthStore((s) => s.user)
  const setUser = useAuthStore((s) => s.setUser)
  const clear = useAuthStore((s) => s.clear)

  /** 每次挂载时拉取最新用户信息 */
  useEffect(() => {
    if (!accessToken) return
    authApi.me().then(setUser).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  /** 昵称编辑状态 */
  const [editingName, setEditingName] = useState(false)
  const [nameInput, setNameInput] = useState('')
  const [savingName, setSavingName] = useState(false)
  const nameInputRef = useRef<HTMLInputElement>(null)

  const startEditName = () => {
    setNameInput(user?.display_name || '')
    setEditingName(true)
  }
  useEffect(() => {
    if (editingName) nameInputRef.current?.focus()
  }, [editingName])

  const submitName = async () => {
    const trimmed = nameInput.trim()
    if (!trimmed || trimmed === user?.display_name) {
      setEditingName(false)
      return
    }
    setSavingName(true)
    try {
      const updated = await updateDisplayName(trimmed)
      setUser(updated)
      setEditingName(false)
    } catch {
      /* 失败保持编辑模式 */
    } finally {
      setSavingName(false)
    }
  }

  const handleNameKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') submitName()
    if (e.key === 'Escape') setEditingName(false)
  }

  /** 登出 */
  const handleLogout = async () => {
    setMenuOpen(false)
    setUserMenuOpen(false)
    try {
      if (refreshToken) await authApi.logout(refreshToken)
    } catch {
      /* 后端登出失败不阻塞本地清理 */
    }
    clear()
    navigate('/login')
  }

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-2 rounded text-sm font-medium transition-all duration-300 ${
      isActive ? 'text-primary-500 bg-primary-50' : 'text-ink-light hover:text-primary-500'
    }`

  const navLinks = (
    <>
      <NavLink to="/" end className={navLinkClass}>
        {t('nav.home')}
      </NavLink>
      {accessToken && (
        <>
          <NavLink to="/app" end className={navLinkClass}>
            {t('nav.dashboard')}
          </NavLink>
          <NavLink to="/app/community" className={navLinkClass}>
            {t('nav.community')}
          </NavLink>
        </>
      )}
    </>
  )

  /** 登录后：用户名称 → 点击展开下拉菜单 */
  const userMenu = (
    <div className="relative">
      <button
        type="button"
        onClick={() => setUserMenuOpen((v) => !v)}
        className="flex items-center gap-1.5 text-sm text-ink-light hover:text-primary-500 transition-colors cursor-pointer"
      >
        <span className="max-w-[120px] truncate">{user?.display_name || user?.email}</span>
        <svg
          className={`w-3.5 h-3.5 transition-transform ${userMenuOpen ? 'rotate-180' : ''}`}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
      </button>

      {userMenuOpen && (
        <>
          {/* 遮罩层：点击外部关闭 */}
          <div
            className="fixed inset-0 z-40"
            onClick={() => setUserMenuOpen(false)}
            aria-hidden
          />
          <div className="absolute right-0 top-full mt-2 w-64 rounded-lg bg-white shadow-soft-lg border border-surface-dark z-50 py-2">
            {/* 用户信息 + 昵称编辑 */}
            <div className="px-4 py-2 border-b border-surface-dark">
              <p className="text-xs text-ink-light truncate" title={user?.email}>
                {user?.email}
              </p>
              {editingName ? (
                <div className="mt-1 flex items-center gap-1">
                  <input
                    ref={nameInputRef}
                    type="text"
                    value={nameInput}
                    onChange={(e) => setNameInput(e.target.value)}
                    onKeyDown={handleNameKeyDown}
                    onBlur={submitName}
                    disabled={savingName}
                    maxLength={20}
                    placeholder={user?.email}
                    className="flex-1 text-sm border border-primary-300 rounded px-2 py-1 focus:outline-none focus:ring-1 focus:ring-primary-400"
                  />
                </div>
              ) : (
                <button
                  type="button"
                  onClick={startEditName}
                  className="mt-1 flex items-center gap-1 text-sm text-ink hover:text-primary-500 transition-colors w-full text-left"
                >
                  <span>{user?.display_name || t('nav.settings')}</span>
                  <svg className="w-3 h-3 opacity-40" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                  </svg>
                </button>
              )}
            </div>

            {/* 主题选择 */}
            <div className="px-4 py-2.5 flex items-center justify-between">
              <label className="text-sm text-ink">{t('nav.theme')}</label>
              <ThemeSwitcher />
            </div>

            {/* 语言选择 */}
            <div className="px-4 py-2.5 flex items-center justify-between border-b border-surface-dark">
              <label className="text-sm text-ink">{t('nav.language')}</label>
              <LanguageSwitcher />
            </div>

            {/* 登出 */}
            <div className="px-4 pt-2">
              <button
                type="button"
                onClick={handleLogout}
                className="w-full text-left text-sm text-error-dark hover:underline py-1"
              >
                {t('nav.logout')}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )

  /** 未登录：登录/注册按钮 + 主题 + 语言选择器 */
  const guestActions = (
    <div className="flex items-center gap-3">
      <ThemeSwitcher />
      <LanguageSwitcher />
      <Link to="/login" className="btn btn-secondary !py-1.5 !px-4 text-sm">
        {t('nav.login')}
      </Link>
      <Link to="/register" className="btn btn-primary !py-1.5 !px-4 text-sm">
        {t('nav.register')}
      </Link>
    </div>
  )

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-50 bg-white shadow-[0_2px_4px_rgba(0,0,0,0.1)] pt-[env(safe-area-inset-top)]">
        <div className="container-page flex items-center justify-between h-16">
          <Link to="/" className="leading-tight">
            <span className="text-xl font-bold text-primary-500 block">{t('app.name')}</span>
            <span className="text-xs text-ink-light block">{t('app.tagline')}</span>
          </Link>

          {/* 桌面端导航 */}
          <nav className="hidden md:flex items-center gap-1">{navLinks}</nav>
          <div className="hidden md:flex items-center gap-3">
            {accessToken ? userMenu : guestActions}
          </div>

          {/* 移动端汉堡按钮 */}
          <button
            type="button"
            className="md:hidden inline-flex h-11 w-11 -mr-2 items-center justify-center text-2xl text-primary-500"
            aria-label={menuOpen ? t('nav.closeMenu') : t('nav.openMenu')}
            onClick={() => setMenuOpen((v) => !v)}
          >
            {menuOpen ? '×' : '☰'}
          </button>
        </div>

        {/* 移动端下拉菜单 */}
        {menuOpen && (
          <>
            <div
              className="md:hidden fixed inset-0 top-16 z-40 bg-black/30"
              onClick={() => setMenuOpen(false)}
              aria-hidden
            />
            <div className="md:hidden border-t border-surface-dark bg-white px-5 py-4 space-y-3 [&>a]:block [&>a]:w-full [&>a]:py-3 [&>a]:text-base relative z-50">
              {navLinks}

              {/* 移动端：主题 + 语言同行 */}
              <div className="flex items-center gap-3 pt-2 border-t border-surface-light">
                <span className="text-sm text-ink-light">{t('nav.theme')}</span>
                <ThemeSwitcher />
                <span className="text-sm text-ink-light ml-2">{t('nav.language')}</span>
                <LanguageSwitcher />
              </div>

              {/* 移动端：昵称编辑 + 登录态 */}
              <div className="pt-2 border-t border-surface-light">
                {accessToken ? (
                  <div className="space-y-3">
                    {editingName ? (
                      <input
                        ref={nameInputRef}
                        type="text"
                        value={nameInput}
                        onChange={(e) => setNameInput(e.target.value)}
                        onKeyDown={handleNameKeyDown}
                        onBlur={submitName}
                        disabled={savingName}
                        maxLength={20}
                        placeholder={user?.email}
                        className="w-full text-sm border border-primary-300 rounded px-2 py-2 focus:outline-none focus:ring-1 focus:ring-primary-400"
                      />
                    ) : (
                      <button
                        type="button"
                        onClick={startEditName}
                        className="flex items-center gap-1 text-sm text-ink-light hover:text-primary-500"
                      >
                        <span className="truncate">{user?.display_name || user?.email}</span>
                        <svg className="w-3.5 h-3.5 opacity-50" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                        </svg>
                      </button>
                    )}
                    <button type="button" onClick={handleLogout} className="btn btn-secondary w-full">
                      {t('nav.logout')}
                    </button>
                  </div>
                ) : (
                  <div className="flex flex-col gap-2">
                    <Link to="/login" className="btn btn-secondary w-full" onClick={() => setMenuOpen(false)}>
                      {t('nav.login')}
                    </Link>
                    <Link to="/register" className="btn btn-primary w-full" onClick={() => setMenuOpen(false)}>
                      {t('nav.register')}
                    </Link>
                  </div>
                )}
              </div>
            </div>
          </>
        )}
      </header>

      {/* 路由出口 */}
      <main className="flex-1">
        <Outlet />
      </main>

      {/* Footer */}
      <footer className="bg-primary-700 text-white mt-16">
        <div className="container-page py-10 flex flex-col gap-8 sm:flex-row sm:items-start sm:justify-between">
          <div className="max-w-md">
            <h3 className="text-white font-bold text-lg mb-2">{t('footer.about.title')}</h3>
            <p className="text-white/70 text-sm">{t('footer.about.description')}</p>
          </div>
          {SIBLING_SITES.length > 0 && (
            <div className="sm:text-right">
              <h3 className="text-white font-semibold mb-3">{t('footer.network.title')}</h3>
              <ul className="space-y-2">
                {SIBLING_SITES.map((site) => (
                  <li key={site.url}>
                    <a
                      href={site.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-white/70 hover:text-white transition-colors duration-300"
                    >
                      {t(site.labelKey)}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        <div className="border-t border-white/10">
          <div className="container-page py-4 pb-[calc(1rem+env(safe-area-inset-bottom))] text-center text-sm text-white/70">
            <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-2 mb-2">
              <Link to="/how-it-works" className="hover:text-white transition-colors duration-300">
                {t('nav.howItWorks')}
              </Link>
              <Link to="/terms" className="hover:text-white transition-colors duration-300">
                {t('footer.legal.terms')}
              </Link>
              <Link to="/privacy" className="hover:text-white transition-colors duration-300">
                {t('footer.legal.privacy')}
              </Link>
            </div>
            <p>{t('footer.copyright', { year: new Date().getFullYear() })}</p>
          </div>
        </div>
      </footer>
    </div>
  )
}