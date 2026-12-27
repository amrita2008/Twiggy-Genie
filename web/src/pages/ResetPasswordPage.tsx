import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowLeft, CheckCircle2 } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { authApi, userFacingError } from '../lib/api'
import { Button } from '../components/Button'
import { Logo } from '../components/Logo'
import { InlineAlert } from '../components/States'

export function ResetPasswordPage() {
  const { clearSession } = useAuth()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [loading, setLoading] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (!token) {
      setError('This password reset link is invalid or has expired.')
      return
    }
    if (password.length < 10) {
      setError('Password must be at least 10 characters.')
      return
    }
    if (password !== confirmPassword) {
      setError('The two passwords do not match.')
      return
    }
    setLoading(true)
    try {
      await authApi.resetPassword(token, password)
      clearSession()
      setSuccess(true)
    } catch (caught) {
      setError(userFacingError(caught))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto grid max-w-5xl gap-0 px-4 py-8 sm:px-6 sm:py-12 lg:grid-cols-[0.9fr_1.1fr]">
      <section className="hidden overflow-hidden rounded-l-3xl bg-wine p-10 text-cream lg:flex lg:flex-col lg:justify-between">
        <Logo onDark />
        <div>
          <p className="text-[11px] font-extrabold uppercase tracking-[0.22em] text-coral">
            Choose a new password
          </p>
          <h1 className="mt-3 max-w-sm font-display text-4xl font-semibold leading-[1.05] text-cream">
            Your account, secured again.
          </h1>
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-cream/75">
            After a successful reset, all existing sessions are signed out and the reset link stops
            working.
          </p>
        </div>
        <p className="text-xs text-cream/60">Minimum 10 characters. Common passwords are rejected.</p>
      </section>

      <section className="card rounded-3xl p-6 sm:p-10 lg:rounded-l-none lg:border-l-0 lg:shadow-none">
        <div className="lg:hidden">
          <Logo />
        </div>
        <h2 className="mt-5 font-display text-3xl font-semibold lg:mt-0">Reset password</h2>
        <p className="mt-1 text-sm text-muted">Enter and confirm your new password.</p>

        {error ? (
          <div className="mt-4">
            <InlineAlert tone="error">{error}</InlineAlert>
          </div>
        ) : null}

        {success ? (
          <div className="mt-6 space-y-4">
            <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-success">
              <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Your password has been reset.</p>
                <p className="mt-1 text-sm">
                  All previous sessions were signed out. Log in with your new password.
                </p>
              </div>
            </div>
            <Link to="/login" className="btn-primary w-full">
              Log in with your new password
            </Link>
          </div>
        ) : (
          <>
            <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
              <div>
                <label htmlFor="reset-password" className="label">
                  New password
                </label>
                <input
                  id="reset-password"
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={10}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="input"
                  placeholder="At least 10 characters"
                />
              </div>
              <div>
                <label htmlFor="reset-confirm" className="label">
                  Confirm new password
                </label>
                <input
                  id="reset-confirm"
                  type="password"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  className="input"
                  placeholder="Repeat your new password"
                />
              </div>
              <Button type="submit" className="w-full" size="lg" loading={loading}>
                Reset password
              </Button>
            </form>
            <p className="mt-6 text-sm text-muted">
              <Link
                to="/login"
                className="inline-flex items-center gap-1 font-bold text-berry hover:underline"
              >
                <ArrowLeft size={14} aria-hidden="true" /> Back to log in
              </Link>
            </p>
          </>
        )}
      </section>
    </div>
  )
}
