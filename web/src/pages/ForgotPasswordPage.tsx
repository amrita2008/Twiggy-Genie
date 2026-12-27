import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { authApi, userFacingError } from '../lib/api'
import { Button } from '../components/Button'
import { Logo } from '../components/Logo'
import { InlineAlert } from '../components/States'

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setSuccess(null)
    if (!email.trim()) {
      setError('Enter your email address.')
      return
    }
    setLoading(true)
    try {
      const result = await authApi.forgotPassword(email.trim())
      setSuccess(result.message)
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
            Password help
          </p>
          <h1 className="mt-3 max-w-sm font-display text-4xl font-semibold leading-[1.05] text-cream">
            Reset your password safely.
          </h1>
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-cream/75">
            We will email a single-use reset link if an account exists for the address you enter.
          </p>
        </div>
        <p className="text-xs text-cream/60">
          For your safety, this page does not reveal whether an email address is registered.
        </p>
      </section>

      <section className="card rounded-3xl p-6 sm:p-10 lg:rounded-l-none lg:border-l-0 lg:shadow-none">
        <div className="lg:hidden">
          <Logo />
        </div>
        <h2 className="mt-5 font-display text-3xl font-semibold lg:mt-0">Forgot password</h2>
        <p className="mt-1 text-sm text-muted">
          Enter the email address you used to create your Twiggy Genie account.
        </p>

        {error ? (
          <div className="mt-4">
            <InlineAlert tone="error">{error}</InlineAlert>
          </div>
        ) : null}
        {success ? (
          <div className="mt-4">
            <InlineAlert tone="success">{success}</InlineAlert>
          </div>
        ) : null}

        <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
          <div>
            <label htmlFor="forgot-email" className="label">
              Email
            </label>
            <input
              id="forgot-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="input"
              placeholder="you@example.com"
            />
          </div>
          <Button type="submit" className="w-full" size="lg" loading={loading}>
            Send reset link
          </Button>
        </form>

        <p className="mt-6 text-sm text-muted">
          <Link to="/login" className="inline-flex items-center gap-1 font-bold text-berry hover:underline">
            <ArrowLeft size={14} aria-hidden="true" /> Back to log in
          </Link>
        </p>
      </section>
    </div>
  )
}
