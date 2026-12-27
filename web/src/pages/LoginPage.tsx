import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowRight, LockKeyhole } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { ApiError, userFacingError } from '../lib/api'
import { safeNextPath } from '../lib/navigation'
import { Button } from '../components/Button'
import { Logo } from '../components/Logo'
import { InlineAlert } from '../components/States'

export function LoginPage() {
  const { status, login } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const next = safeNextPath(searchParams.get('next'))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  if (status === 'authenticated') {
    return <Navigate to={next} replace />
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (!email.trim() || !password) {
      setError('Enter your email and password.')
      return
    }
    setLoading(true)
    try {
      await login(email.trim(), password)
      navigate(next, { replace: true })
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'UNAUTHENTICATED') {
        setError('Email or password is not correct.')
      } else {
        setError(userFacingError(caught))
      }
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
            Welcome back
          </p>
          <h1 className="mt-3 max-w-sm font-display text-4xl font-semibold leading-[1.05] text-cream">
            Good food is waiting for you.
          </h1>
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-cream/75">
            Sign in to see restaurants that fit your city, diet and declared allergens. Your profile
            stays in one place.
          </p>
        </div>
        <p className="inline-flex items-center gap-2 text-xs text-cream/60">
          <LockKeyhole size={14} aria-hidden="true" /> Session cookies are HttpOnly and are never
          stored in browser JavaScript.
        </p>
      </section>

      <section className="card rounded-3xl p-6 sm:p-10 lg:rounded-l-none lg:border-l-0 lg:shadow-none">
        <div className="lg:hidden">
          <Logo />
        </div>
        <h2 className="mt-5 font-display text-3xl font-semibold lg:mt-0">Log in</h2>
        <p className="mt-1 text-sm text-muted">Use the account you created for Twiggy Genie.</p>

        {error ? (
          <div className="mt-4">
            <InlineAlert tone="error">{error}</InlineAlert>
          </div>
        ) : null}

        <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
          <div>
            <label htmlFor="login-email" className="label">
              Email
            </label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="input"
              placeholder="you@example.com"
            />
          </div>
          <div>
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="login-password" className="label">
                Password
              </label>
              <Link
                to="/forgot-password"
                className="text-xs font-bold text-berry hover:underline"
              >
                Forgot Password?
              </Link>
            </div>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="input"
              placeholder="Your password"
            />
          </div>
          <Button type="submit" className="w-full" size="lg" loading={loading}>
            Log in <ArrowRight size={16} aria-hidden="true" />
          </Button>
        </form>

        <p className="mt-6 text-sm text-muted">
          New to Twiggy Genie?{' '}
          <Link to={`/signup${next !== '/' ? `?next=${encodeURIComponent(next)}` : ''}`} className="font-bold text-berry hover:underline">
            Create an account
          </Link>
        </p>
      </section>
    </div>
  )
}
