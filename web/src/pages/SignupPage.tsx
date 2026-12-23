import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { ChevronDown, Info } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { userFacingError } from '../lib/api'
import {
  CITIES,
  DIETS,
  KNOWN_ALLERGENS,
  allergenLabel,
  dietLabel,
} from '../lib/format'
import { safeNextPath } from '../lib/navigation'
import type { Diet } from '../types/api'
import { Button } from '../components/Button'
import { Logo } from '../components/Logo'
import { InlineAlert } from '../components/States'

function normalizeToken(value: string): string {
  return value.trim().toLowerCase().replace(/[\s-]+/g, '_')
}

export function SignupPage() {
  const { status, signup } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const next = safeNextPath(searchParams.get('next'))

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('')
  const [diet, setDiet] = useState<Diet>('veg')
  const [allergens, setAllergens] = useState<string[]>([])
  const [otherAllergen, setOtherAllergen] = useState('')
  const [budget, setBudget] = useState('500')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  if (status === 'authenticated') {
    return <Navigate to={next} replace />
  }

  function toggleAllergen(token: string) {
    setAllergens((current) =>
      current.includes(token) ? current.filter((item) => item !== token) : [...current, token],
    )
  }

  function addOtherAllergen() {
    const token = normalizeToken(otherAllergen)
    if (!token) return
    if (!allergens.includes(token)) setAllergens((current) => [...current, token])
    setOtherAllergen('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (!email.trim()) {
      setError('Enter your email address.')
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
    const budgetNumber = Number(budget)
    if (!Number.isFinite(budgetNumber) || budgetNumber < 1 || budgetNumber > 100000) {
      setError('Enter a valid default budget between ₹1 and ₹100,000.')
      return
    }
    setLoading(true)
    try {
      await signup({
        email: email.trim(),
        password,
        profile: {
          address: address.trim() || null,
          city,
          diet,
          allergens,
          default_budget_inr: Math.round(budgetNumber),
        },
      })
      navigate(next, { replace: true })
    } catch (caught) {
      setError(userFacingError(caught))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-12">
      <div className="mb-6 flex items-center justify-between">
        <Logo />
        <Link to="/login" className="btn-secondary btn-sm">
          Already have an account? Log in
        </Link>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_1.15fr]">
        <section className="hidden rounded-3xl bg-wine p-10 text-cream lg:flex lg:flex-col">
          <p className="text-[11px] font-extrabold uppercase tracking-[0.22em] text-coral">
            Join Twiggy Genie
          </p>
          <h1 className="mt-3 font-display text-4xl font-semibold leading-[1.05] text-cream">
            Set your food profile once. Every menu respects it.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-cream/75">
            Your city decides which restaurants appear. Your diet and declared allergens filter every
            menu, cart add and order check on the server.
          </p>
          <div className="mt-8 space-y-3 text-sm text-cream/85">
            <p className="rounded-xl border border-cream/15 p-3.5">
              <strong className="text-cream">No guessing on allergens.</strong> Dishes with unverified
              allergen data are hidden when you declare allergens.
            </p>
            <p className="rounded-xl border border-cream/15 p-3.5">
              <strong className="text-cream">No automatic vegan claims.</strong> Vegan compatibility is
              shown only when the dataset marks it true.
            </p>
            <p className="rounded-xl border border-cream/15 p-3.5">
              <strong className="text-cream">You approve every order.</strong> Genie asks first and the
              backend checks your confirmation.
            </p>
          </div>
        </section>

        <section className="card rounded-3xl p-6 sm:p-8">
          <h2 className="font-display text-3xl font-semibold">Create your account</h2>
          <p className="mt-1 text-sm text-muted">
            Takes a moment. You can change these values later in your profile.
          </p>

          {error ? (
            <div className="mt-4">
              <InlineAlert tone="error">{error}</InlineAlert>
            </div>
          ) : null}

          <form onSubmit={submit} className="mt-5 space-y-5" noValidate>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="signup-email" className="label">
                  Email
                </label>
                <input
                  id="signup-email"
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
                <label htmlFor="signup-city" className="label">
                  Delivery city
                </label>
                <div className="relative">
                  <select
                    id="signup-city"
                    value={city}
                    onChange={(event) => setCity(event.target.value)}
                    className="input appearance-none pr-8"
                  >
                    {CITIES.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                  <ChevronDown size={15} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
                </div>
              </div>
              <div>
                <label htmlFor="signup-password" className="label">
                  Password
                </label>
                <input
                  id="signup-password"
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={10}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="input"
                  placeholder="At least 10 characters"
                />
                <p className="mt-1 text-[11px] text-muted">Minimum 10 characters. Common passwords are rejected.</p>
              </div>
              <div>
                <label htmlFor="signup-confirm" className="label">
                  Confirm password
                </label>
                <input
                  id="signup-confirm"
                  type="password"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  className="input"
                  placeholder="Repeat your password"
                />
              </div>
            </div>

            <div className="border-t border-line pt-5">
              <p className="section-eyebrow">Food profile</p>
              <div className="mt-3 grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="signup-address" className="label">
                    Delivery address <span className="normal-case tracking-normal">(optional)</span>
                  </label>
                  <input
                    id="signup-address"
                    type="text"
                    autoComplete="street-address"
                    value={address}
                    onChange={(event) => setAddress(event.target.value)}
                    className="input"
                    placeholder="Flat, street, area"
                  />
                </div>
                <div>
                  <label htmlFor="signup-diet" className="label">
                    Diet
                  </label>
                  <select
                    id="signup-diet"
                    value={diet}
                    onChange={(event) => setDiet(event.target.value as Diet)}
                    className="input"
                  >
                    {DIETS.map((item) => (
                      <option key={item} value={item}>
                        {dietLabel(item)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <span className="label">Declared allergens</span>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {KNOWN_ALLERGENS.map((token) => (
                      <label key={token} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-2 text-sm">
                        <input
                          type="checkbox"
                          className="h-4 w-4 accent-magenta"
                          checked={allergens.includes(token)}
                          onChange={() => toggleAllergen(token)}
                        />
                        {allergenLabel(token)}
                      </label>
                    ))}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <label htmlFor="signup-other-allergen" className="sr-only">
                      Other allergen
                    </label>
                    <input
                      id="signup-other-allergen"
                      type="text"
                      value={otherAllergen}
                      onChange={(event) => setOtherAllergen(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') {
                          event.preventDefault()
                          addOtherAllergen()
                        }
                      }}
                      placeholder="Other allergen (e.g. sesame)"
                      className="input min-h-10 flex-1 text-sm"
                    />
                    <Button variant="secondary" size="sm" onClick={addOtherAllergen}>
                      Add
                    </Button>
                  </div>
                  {allergens.length > 0 ? (
                    <p className="mt-2 text-xs text-muted">
                      Selected: {allergens.map(allergenLabel).join(', ')}
                    </p>
                  ) : (
                    <p className="mt-2 text-xs text-muted">Leave empty if you have no declared allergens.</p>
                  )}
                </div>
                <div>
                  <label htmlFor="signup-budget" className="label">
                    Default budget (₹)
                  </label>
                  <input
                    id="signup-budget"
                    type="number"
                    min={1}
                    max={100000}
                    step={50}
                    value={budget}
                    onChange={(event) => setBudget(event.target.value)}
                    className="input"
                  />
                  <p className="mt-1 text-[11px] text-muted">Used for cart budget warnings. It does not block orders.</p>
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2 rounded-lg bg-berry-soft/60 p-3 text-xs leading-relaxed text-berry">
              <Info size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>
                By creating an account, you accept that menu results and cart checks use this profile.
                You can update your profile at any time.
              </span>
            </div>

            <Button type="submit" size="lg" className="w-full" loading={loading}>
              Create account
            </Button>
          </form>
        </section>
      </div>
    </div>
  )
}
