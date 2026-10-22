/**
 * 邮箱验证结果页：读取 URL 中的 ?token=，调用 GET /verify-email（根路径，不在 /api/v1 下）。
 * 后端返回 HTML（非 JSON），此处仅依据 HTTP 状态码展示成功/失败文案。
 */
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { authApi } from '@/lib/api'

type VerifyState = 'verifying' | 'success' | 'failed' | 'missing'

export default function VerifyEmail() {
  const { t } = useTranslation()
  const [searchParams] = useSearchParams()
  const [state, setState] = useState<VerifyState>('verifying')

  const token = searchParams.get('token')

  useEffect(() => {
    if (!token) {
      setState('missing')
      return
    }

    let cancelled = false
    authApi
      .verifyEmail(token)
      .then((res) => {
        if (!cancelled) setState(res.ok ? 'success' : 'failed')
      })
      .catch(() => {
        if (!cancelled) setState('failed')
      })
    return () => {
      cancelled = true
    }
  }, [token])

  return (
    <div className="bg-surface-light py-16">
      <div className="container-page">
        <div className="card max-w-md mx-auto p-10 text-center">
          {state === 'verifying' && (
            <>
              {/* 加载 spinner：紫色圆环 */}
              <div
                className="w-14 h-14 mx-auto mb-6 border-4 border-primary-200 border-t-primary-500 rounded-full animate-spin"
                aria-hidden="true"
              />
              <p className="text-ink-light">{t('verifyEmail.verifying')}</p>
            </>
          )}

          {state === 'success' && (
            <>
              <div className="w-16 h-16 mx-auto mb-6 rounded-full bg-success-light text-success-dark text-3xl font-bold flex items-center justify-center" aria-hidden="true">
                ✓
              </div>
              <h1 className="text-xl font-bold text-ink mb-6">{t('verifyEmail.success')}</h1>
              <Link to="/login" className="btn btn-primary w-full">
                {t('verifyEmail.successCta')}
              </Link>
            </>
          )}

          {(state === 'failed' || state === 'missing') && (
            <>
              <div className="w-16 h-16 mx-auto mb-6 rounded-full bg-error-light text-error-dark text-3xl font-bold flex items-center justify-center" aria-hidden="true">
                ×
              </div>
              <h1 className="text-xl font-bold text-ink mb-6">
                {state === 'missing' ? t('verifyEmail.missingToken') : t('verifyEmail.failed')}
              </h1>
              <Link to="/login" className="btn btn-secondary w-full">
                {t('verifyEmail.failedCta')}
              </Link>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
