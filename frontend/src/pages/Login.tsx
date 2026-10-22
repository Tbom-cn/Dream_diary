/**
 * 登录页：OAuth2 密码模式表单。
 * 403 pending_verification → 提示先验证邮箱；401 → 凭证错误；成功 → /app。
 * 注册成功跳转过来时（location.state.registered）展示成功提示。
 */
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { ApiError, authApi } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

export default function Login() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const location = useLocation()
  const setSession = useAuthStore((s) => s.setSession)
  const setUser = useAuthStore((s) => s.setUser)

  const registered = (location.state as { registered?: boolean } | null)?.registered === true

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errorKey, setErrorKey] = useState<'login.pendingVerification' | 'login.invalidCredentials' | 'login.genericError' | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (submitting) return

    setSubmitting(true)
    setErrorKey(null)
    try {
      // OAuth2 密码模式：username 字段即 email
      const form = new URLSearchParams()
      form.set('username', email.trim())
      form.set('password', password)

      const tokens = await authApi.login(form)
      setSession(tokens, null)
      // 尽力拉取用户信息（失败不阻塞进入应用）
      try {
        setUser(await authApi.me())
      } catch {
        /* /me 失败可忽略 */
      }
      navigate('/app')
    } catch (err) {
      if (err instanceof ApiError) {
        // 后端实际返回 email_not_verified；兼容规格草案中的 pending_verification
        if (
          err.status === 403 &&
          (err.detail === 'email_not_verified' || err.detail === 'pending_verification')
        ) {
          setErrorKey('login.pendingVerification')
        } else if (err.status === 401) {
          setErrorKey('login.invalidCredentials')
        } else {
          setErrorKey('login.genericError')
        }
      } else {
        setErrorKey('login.genericError')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="bg-surface-light py-12">
      <div className="container-page">
        <div className="card max-w-md mx-auto p-8">
          <h1 className="text-2xl font-bold text-ink text-center">{t('login.title')}</h1>
          <p className="text-ink-light text-sm text-center mt-2 mb-8">{t('login.subtitle')}</p>

          {/* 注册成功提示（从注册页跳转而来） */}
          {registered && (
            <div className="mb-5 rounded px-4 py-3 text-sm bg-success-light text-success-dark" role="status">
              {t('register.success')}
            </div>
          )}

          {/* 错误提示 */}
          {errorKey && (
            <div role="alert" className="mb-5 border border-error/30 rounded px-4 py-3 text-sm bg-error-light text-error-dark">
              {t(errorKey)}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label htmlFor="login-email" className="form-label">
                {t('login.email.label')}
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                required
                className="input-field"
                placeholder={t('login.email.placeholder')}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="login-password" className="form-label">
                {t('login.password.label')}
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                className="input-field"
                placeholder={t('login.password.placeholder')}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary w-full" disabled={submitting}>
              {submitting ? t('login.submitting') : t('login.submit')}
            </button>
          </form>

          <p className="text-sm text-ink-light text-center mt-6">
            {t('login.noAccount')}{' '}
            <Link to="/register" className="font-medium">
              {t('login.registerLink')}
            </Link>
          </p>
        </div>
      </div>
    </div>
  )
}
