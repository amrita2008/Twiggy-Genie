import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronDown, LogOut, Plus, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { userFacingError } from '../lib/api'
import {
  CITIES,
  DIETS,
  KNOWN_ALLERGENS,
  allergenLabel,
  dietLabel,
} from '../lib/format'
import type { Diet, ProfileUpdate } from '../types/api'
import { Button } from '../components/Button'
import { InlineAlert } from '../components/States'

function normalizeToken(value: string): string {
  return value.trim().toLowerCase().replace(/[\s-]+/g, '_')
}

function sameSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false
  const setB = new Set(b)
  return a.every((item) => setB.has(item))
}

export function ProfilePage() {
  const { user, profile, updateProfile, logout } = useAuth()
  const navigate = useNavigate()
  const [address, setAddress] = useState('')
  const [city, setCity] = useState('')
  const [diet, setDiet] = useState<Diet>('veg')
  const [allergens, setAllergens] = useState<string[]>([])
  const [budget, setBudget] = useState('')
  const [otherAllergen, setOtherAllergen] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [loggingOut, setLoggingOut] = useState(false)

  useEffect(() => {
    if (!profile) return
    setAddress(profile.address ?? '')
    setCity(profile.city)
    setDiet(profile.diet)
    setAllergens(profile.allergens)
    setBudget(String(profile.default_budget_inr))
    setSaved(false)
    setError(null)
  }, [profile])

  const patch = useMemo<ProfileUpdate>(() => {
    if (!profile) return {}
    const updates: ProfileUpdate = {}
    if (address.trim() !== (profile.address ?? '')) {
      updates.address = address.trim() || null
    }
    if (city && city !== profile.city) updates.city = city
    if (diet !== profile.diet) updates.diet = diet
    if (!sameSet(allergens, profile.allergens)) updates.allergens = allergens
    const budgetNumber = Number(budget)
    if (
      Number.isFinite(budgetNumber) &&
      budgetNumber > 0 &&
      Math.round(budgetNumber) !== profile.default_budget_inr
    ) {
      updates.default_budget_inr = Math.round(budgetNumber)
    }
    return updates
  }, [profile, address, city, diet, allergens, budget])

  const dirty = Object.keys(patch).length > 0

  if (!profile) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
        <InlineAlert tone="info">Loading your profile…</InlineAlert>
      </div>
    )
  }

  function toggleAllergen(token: string) {
    setSaved(false)
    setAllergens((current) =>
      current.includes(token) ? current.filter((item) => item !== token) : [...current, token],
    )
  }

  function addOtherAllergen() {
    const token = normalizeToken(otherAllergen)
    if (!token) return
    setSaved(false)
    if (!allergens.includes(token)) setAllergens((current) => [...current, token])
    setOtherAllergen('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setSaved(false)
    if (patch.default_budget_inr === undefined) {
      const budgetNumber = Number(budget)
      if (!Number.isFinite(budgetNumber) || budgetNumber < 1 || budgetNumber > 100000) {
        setError('Enter a default budget between ₹1 and ₹100,000.')
        return
      }
    }
    if (!dirty) {
      setSaved(true)
      return
    }
    setSaving(true)
    try {
      await updateProfile(patch)
      setSaved(true)
    } catch (caught) {
      setError(userFacingError(caught))
    } finally {
      setSaving(false)
    }
  }

  async function handleLogout() {
    setLoggingOut(true)
    await logout()
    navigate('/login', { replace: true })
  }

  const extraAllergens = allergens.filter((token) => !KNOWN_ALLERGENS.includes(token))

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="section-eyebrow">Settings</p>
          <h1 className="mt-1 text-3xl font-semibold sm:text-4xl">Your food preferences</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">
            These values are applied on the server to every search, menu, cart add and order check.
            Changes apply to future recommendations, carts and orders.
          </p>
        </div>
        <div className="inline-flex items-center gap-2 rounded-lg border border-berry/15 bg-berry-soft/60 px-3 py-2 text-xs font-semibold text-berry">
          <ShieldCheck size={15} aria-hidden="true" /> {dietLabel(profile.diet)} ·{' '}
          {profile.allergens.length > 0
            ? `${profile.allergens.length} declared ${profile.allergens.length === 1 ? 'allergen' : 'allergens'}`
            : 'No allergens declared'}
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <section className="card p-5 sm:p-6" aria-labelledby="profile-form-heading">
          <h2 id="profile-form-heading" className="font-display text-2xl font-semibold">
            Food Preferences
          </h2>
          {error ? (
            <div className="mt-4">
              <InlineAlert tone="error">{error}</InlineAlert>
            </div>
          ) : null}
          {saved && !dirty ? (
            <div className="mt-4">
              <InlineAlert tone="success">Your profile is saved.</InlineAlert>
            </div>
          ) : null}

          <form onSubmit={submit} className="mt-5 space-y-5" noValidate>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="profile-address" className="label">
                  Delivery address
                </label>
                <input
                  id="profile-address"
                  type="text"
                  autoComplete="street-address"
                  value={address}
                  onChange={(event) => {
                    setSaved(false)
                    setAddress(event.target.value)
                  }}
                  className="input"
                  placeholder="Flat, street, area"
                />
                <p className="mt-1 text-[11px] text-muted">
                  Leave empty to use your city as the delivery address.
                </p>
              </div>
              <div>
                <label htmlFor="profile-city" className="label">
                  City
                </label>
                <div className="relative">
                  <select
                    id="profile-city"
                    value={city}
                    onChange={(event) => {
                      setSaved(false)
                      setCity(event.target.value)
                    }}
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
                <label htmlFor="profile-diet" className="label">
                  Diet
                </label>
                <select
                  id="profile-diet"
                  value={diet}
                  onChange={(event) => {
                    setSaved(false)
                    setDiet(event.target.value as Diet)
                  }}
                  className="input"
                >
                  {DIETS.map((item) => (
                    <option key={item} value={item}>
                      {dietLabel(item)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="profile-budget" className="label">
                  Default budget (₹)
                </label>
                <input
                  id="profile-budget"
                  type="number"
                  min={1}
                  max={100000}
                  step={50}
                  value={budget}
                  onChange={(event) => {
                    setSaved(false)
                    setBudget(event.target.value)
                  }}
                  className="input"
                />
                <p className="mt-1 text-[11px] text-muted">Used for over-budget warnings in cart and preview.</p>
              </div>
            </div>

            <div>
              <span className="label">Declared allergens</span>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {[...KNOWN_ALLERGENS, ...extraAllergens].map((token) => (
                  <label key={token} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-2 text-sm">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-magenta"
                      checked={allergens.includes(token)}
                      onChange={() => toggleAllergen(token)}
                    />
                    <span className="capitalize">{allergenLabel(token)}</span>
                  </label>
                ))}
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                <label htmlFor="profile-other-allergen" className="sr-only">
                  Other allergen
                </label>
                <input
                  id="profile-other-allergen"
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
                  <Plus size={13} aria-hidden="true" /> Add
                </Button>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-muted">
                An empty list means no declared allergens. Dishes with missing allergen data are
                treated as unknown and hidden when you declare allergens. We never infer allergens or
                vegan compatibility from a dish name or description.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
              <Button type="submit" loading={saving} disabled={!dirty && budget === String(profile.default_budget_inr)}>
                Save changes
              </Button>
              {dirty ? (
                <span className="text-xs font-medium text-warning">You have unsaved changes.</span>
              ) : (
                <span className="text-xs text-muted">No changes to save.</span>
              )}
            </div>
          </form>
        </section>

        <aside className="space-y-4">
          <section className="card p-5" aria-labelledby="account-heading">
            <h2 id="account-heading" className="font-display text-xl font-semibold">
              Account
            </h2>
            <p className="mt-2 text-xs font-bold uppercase tracking-wider text-muted">Email</p>
            <p className="break-all text-sm font-semibold">{user?.email}</p>
            <Button
              variant="secondary"
              className="mt-4 w-full"
              loading={loggingOut}
              onClick={() => void handleLogout()}
            >
              <LogOut size={15} aria-hidden="true" /> Log out
            </Button>
          </section>
          <section className="rounded-2xl border border-berry/15 bg-berry-soft/60 p-5 text-sm text-berry">
            <p className="font-display text-lg font-semibold">How your profile is used</p>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed">
              <li>• City selects which restaurants appear in search and menus.</li>
              <li>• Diet and vegan compatibility filter dishes on the server.</li>
              <li>• Declared allergens remove conflicting and unverified dishes.</li>
              <li>• Budget creates warnings but never blocks an order by itself.</li>
            </ul>
          </section>
        </aside>
      </div>
    </div>
  )
}
