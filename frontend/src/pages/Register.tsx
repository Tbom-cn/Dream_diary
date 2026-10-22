/**
 * 注册页：3 步向导。
 * Step1 年龄门槛（出生年份 + 国家两位码）；Step2 账号信息；Step3 同意项 + 提交。
 * 契约（backend/app/routers/auth.py）：
 * - 422 "age_gate_failed" → 回退 Step1；409 "email_already_registered" → 回退 Step2；
 * - 三同意项服务端强制全接受（terms_of_service / privacy_policy / age_declaration）；
 * - dev 下 email_auto_verify=true 时注册响应直接附带 token 对 → 自动登录进入 /app；
 *   否则跳转 /login 引导先完成邮箱验证。
 */
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Trans, useTranslation } from 'react-i18next'
import { ApiError, authApi } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import type { RegisterPayload, TokenPair, User } from '@/types'

/** 常用国家两位码（en.json register.countries 提供展示名） */
const COMMON_COUNTRIES = ['US', 'CA', 'CN', 'GB', 'AU', 'DE', 'FR', 'JP', 'KR', 'SG', 'IN', 'BR', 'MX'] as const

/** 浏览器时区（IANA 名称），注册时随 payload 上报（服务端用 ZoneInfo 校验） */
const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone

/** 按出生年份估算年龄（门槛校验用；服务端同样按当前年份计算） */
function calcAge(birthYear: number): number {
  return new Date().getFullYear() - birthYear
}

type StepId = 1 | 2 | 3
type ConsentKey = 'terms_of_service' | 'privacy_policy' | 'age_declaration'
type StepErrorKey =
  | 'errors.ageGate'
  | 'errors.invalidBirthYear'
  | 'errors.countryRequired'
  | 'errors.emailInvalid'
  | 'errors.passwordShort'
  | 'errors.passwordMismatch'
  | 'errors.emailTaken'
  | 'errors.consentsRequired'
  | 'errors.generic'

/** 错误提示条：role=alert；warning 态用于同意项未全勾的软提示 */
function ErrorNotice({ message, tone = 'error' }: { message: string; tone?: 'error' | 'warning' }) {
  const toneClass =
    tone === 'warning'
      ? 'bg-warning-light text-warning-dark border-warning/30'
      : 'bg-error-light text-error-dark border-error/30'
  return (
    <div role="alert" className={`border rounded px-4 py-3 text-sm ${toneClass}`}>
      {message}
    </div>
  )
}

/** 三同意项初始状态：默认全部勾选（服务端要求三项全 true） */
const INITIAL_CONSENTS: Record<ConsentKey, boolean> = {
  terms_of_service: true,
  privacy_policy: true,
  age_declaration: true,
}

const CONSENT_ORDER: ConsentKey[] = ['terms_of_service', 'privacy_policy', 'age_declaration']

/** 同意项对应的协议正文路径：在说明文案中的协议名称上挂超链接（通过 Trans 的 docLink 组件） */
const CONSENT_DOC_LINKS: Partial<Record<ConsentKey, string>> = {
  terms_of_service: '/terms',
  privacy_policy: '/privacy',
}

const STEP_TITLE_KEYS = ['age', 'account', 'consents'] as const

export default function Register() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const setSession = useAuthStore((s) => s.setSession)
  // 分享落地页 CTA 转介归因（/register?ref={token}）
  const [searchParams] = useSearchParams()
  const refToken = searchParams.get('ref')

  const [step, setStep] = useState<StepId>(1)
  const [birthYear, setBirthYear] = useState('')
  const [country, setCountry] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [consents, setConsents] = useState<Record<ConsentKey, boolean>>(INITIAL_CONSENTS)
  /** 各步骤错误：存 i18n key，渲染时再翻译 */
  const [stepErrors, setStepErrors] = useState<Partial<Record<StepId, StepErrorKey>>>({})
  const [submitting, setSubmitting] = useState(false)

  const setStepError = (target: StepId, key: StepErrorKey | undefined) => {
    setStepErrors((prev) => ({ ...prev, [target]: key }))
  }

  /** Step1：年龄门槛与国家校验（与服务端 birth_year 1900 起的约束一致） */
  const handleStep1 = () => {
    const currentYear = new Date().getFullYear()
    const year = Number(birthYear.trim())

    if (!birthYear.trim() || !Number.isInteger(year) || year < 1900 || year > currentYear) {
      setStepError(1, 'errors.invalidBirthYear')
      return
    }
    if (calcAge(year) < 18) {
      setStepError(1, 'errors.ageGate')
      return
    }
    if (!country) {
      setStepError(1, 'errors.countryRequired')
      return
    }
    setStepError(1, undefined)
    setStep(2)
  }

  /** Step2：邮箱与密码校验（服务端密码约束为 8–128 位） */
  const handleStep2 = () => {
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setStepError(2, 'errors.emailInvalid')
      return
    }
    if (password.length < 8) {
      setStepError(2, 'errors.passwordShort')
      return
    }
    if (password !== confirmPassword) {
      setStepError(2, 'errors.passwordMismatch')
      return
    }
    setStepError(2, undefined)
    setStep(3)
  }

  /** Step3：三项全勾才可提交；按服务端错误码回退对应步骤 */
  const handleStep3 = async () => {
    if (!canSubmit || submitting) return

    const payload: RegisterPayload = {
      email: email.trim(),
      password,
      birth_year: Number(birthYear.trim()),
      country: country.toUpperCase(),
      timezone: TIMEZONE,
      consents: {
        terms_of_service: consents.terms_of_service,
        privacy_policy: consents.privacy_policy,
        age_declaration: consents.age_declaration,
      },
      ...(refToken ? { referrer_share_token: refToken } : {}),
    }

    setSubmitting(true)
    try {
      const result = await authApi.register(payload)

      if (result.access_token && result.refresh_token) {
        // auto-verify 模式：注册即激活，后端直接签发 token 对 → 自动登录进入应用
        const tokens: TokenPair = {
          access_token: result.access_token,
          refresh_token: result.refresh_token,
          token_type: result.token_type ?? 'bearer',
        }
        const user: User = {
          id: result.id,
          email: result.email,
          status: result.status,
          birth_year: result.birth_year,
          country: result.country,
          timezone: result.timezone,
          created_at: result.created_at,
        }
        setSession(tokens, user)
        navigate('/app', { replace: true })
      } else {
        // 邮箱验证流程：跳登录页并携带成功提示
        navigate('/login', { replace: true, state: { registered: true } })
      }
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 422 && err.detail === 'age_gate_failed') {
          setStep(1)
          setStepError(1, 'errors.ageGate')
        } else if (err.status === 409) {
          // "email_already_registered"
          setStep(2)
          setStepError(2, 'errors.emailTaken')
        } else if (err.status === 422 && err.detail === 'consents_required') {
          setStepError(3, 'errors.consentsRequired')
        } else {
          // 其余 422（Pydantic 校验数组 / invalid_timezone 等）与未知错误
          setStepError(3, 'errors.generic')
        }
      } else {
        setStepError(3, 'errors.generic')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const canSubmit =
    consents.terms_of_service && consents.privacy_policy && consents.age_declaration

  /** 切换同意项勾选状态（取消勾选时提交按钮禁用并给出警示） */
  const toggleConsent = (type: ConsentKey) => {
    setConsents((prev) => ({ ...prev, [type]: !prev[type] }))
  }

  const stepError = stepErrors[step]

  return (
    <div className="bg-surface-light py-12">
      <div className="container-page">
        <div className="card max-w-md mx-auto p-8">
          <h1 className="text-2xl font-bold text-ink text-center">{t('register.title')}</h1>
          <p className="text-ink-light text-sm text-center mt-2 mb-8">{t('register.subtitle')}</p>

          {/* 步骤指示器 */}
          <div className="flex items-center justify-center gap-2 mb-6">
            {([1, 2, 3] as StepId[]).map((n) => (
              <div key={n} className="flex items-center gap-2">
                <div
                  className={`w-8 h-8 rounded-full text-sm font-bold flex items-center justify-center transition-all duration-300 ${
                    n < step
                      ? 'bg-primary-700 text-white'
                      : n === step
                        ? 'bg-primary-500 text-white'
                        : 'bg-surface-dark text-ink-light'
                  }`}
                >
                  {n}
                </div>
                {n < 3 && <div className="w-8 h-0.5 bg-surface-dark" />}
              </div>
            ))}
          </div>
          <p className="text-xs text-ink-light text-center mb-6">
            {t('register.stepOf', { current: step, total: 3 })} —{' '}
            {t(`register.stepTitles.${STEP_TITLE_KEYS[step - 1]}`)}
          </p>

          {stepError && (
            <div className="mb-5">
              <ErrorNotice message={t(stepError)} />
            </div>
          )}

          {/* Step 1：年龄门槛 */}
          {step === 1 && (
            <div className="space-y-5">
              <div>
                <label htmlFor="birth-year" className="form-label">
                  {t('register.birthYear.label')}
                </label>
                <input
                  id="birth-year"
                  type="number"
                  inputMode="numeric"
                  className="input-field"
                  placeholder={t('register.birthYear.placeholder')}
                  value={birthYear}
                  onChange={(e) => setBirthYear(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="country" className="form-label">
                  {t('register.country.label')}
                </label>
                <select
                  id="country"
                  className="input-field"
                  value={country}
                  onChange={(e) => setCountry(e.target.value)}
                >
                  <option value="">{t('register.country.placeholder')}</option>
                  {COMMON_COUNTRIES.map((code) => (
                    <option key={code} value={code}>
                      {t(`register.countries.${code}`)}
                    </option>
                  ))}
                </select>
              </div>
              <button type="button" onClick={handleStep1} className="btn btn-primary w-full">
                {t('register.continue')}
              </button>
            </div>
          )}

          {/* Step 2：账号信息 */}
          {step === 2 && (
            <div className="space-y-5">
              <div>
                <label htmlFor="email" className="form-label">
                  {t('register.email.label')}
                </label>
                <input
                  id="email"
                  type="email"
                  autoComplete="email"
                  className="input-field"
                  placeholder={t('register.email.placeholder')}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="password" className="form-label">
                  {t('register.password.label')}
                </label>
                <input
                  id="password"
                  type="password"
                  autoComplete="new-password"
                  className="input-field"
                  placeholder={t('register.password.placeholder')}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="confirm-password" className="form-label">
                  {t('register.confirmPassword.label')}
                </label>
                <input
                  id="confirm-password"
                  type="password"
                  autoComplete="new-password"
                  className="input-field"
                  placeholder={t('register.confirmPassword.placeholder')}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                />
              </div>
              <div className="flex gap-3">
                <button type="button" onClick={() => setStep(1)} className="btn btn-secondary flex-1">
                  {t('register.back')}
                </button>
                <button type="button" onClick={handleStep2} className="btn btn-primary flex-1">
                  {t('register.continue')}
                </button>
              </div>
            </div>
          )}

          {/* Step 3：同意项（服务端要求三项全部接受） */}
          {step === 3 && (
            <div className="space-y-5">
              {CONSENT_ORDER.map((type) => (
                <div key={type} className="flex items-start gap-3">
                  <input
                    id={`consent-${type}`}
                    type="checkbox"
                    className="mt-1 accent-primary-500"
                    checked={consents[type]}
                    onChange={() => toggleConsent(type)}
                  />
                  <label htmlFor={`consent-${type}`} className="text-sm cursor-pointer">
                    <span className="font-semibold text-ink block">
                      {t(`register.consents.${type}.title`)}
                    </span>
                    <span className="text-ink-light">
                      <Trans
                        i18nKey={`register.consents.${type}.description`}
                        components={{
                          docLink: CONSENT_DOC_LINKS[type] ? (
                            <Link
                              to={CONSENT_DOC_LINKS[type]!}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-primary-500 hover:underline"
                            />
                          ) : (
                            <span />
                          ),
                        }}
                      />
                    </span>
                  </label>
                </div>
              ))}

              <p className="text-xs text-ink-light">{t('register.timezoneNote', { timezone: TIMEZONE })}</p>

              {!canSubmit && <ErrorNotice tone="warning" message={t('errors.consentsRequired')} />}

              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="btn btn-secondary flex-1"
                  disabled={submitting}
                >
                  {t('register.back')}
                </button>
                <button
                  type="button"
                  onClick={handleStep3}
                  className="btn btn-primary flex-1"
                  disabled={!canSubmit || submitting}
                >
                  {submitting ? t('register.submitting') : t('register.submit')}
                </button>
              </div>
            </div>
          )}

          <p className="text-sm text-ink-light text-center mt-6">
            {t('login.noAccount')}{' '}
            <Link to="/login" className="font-medium">
              {t('login.registerLink')}
            </Link>
          </p>
        </div>
      </div>
    </div>
  )
}
