import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Clock, Filter, RefreshCw, Search, SearchX, SlidersHorizontal } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { restaurantsApi, userFacingError, type SearchParams } from '../lib/api'
import { CUISINES, allergenLabel, dietLabel } from '../lib/format'
import type { SearchResponse } from '../types/api'
import { Button } from '../components/Button'
import { RestaurantCard } from '../components/RestaurantCard'
import { EmptyState, ErrorState, InlineAlert } from '../components/States'

const LIMIT = 12

function parseNumber(value: string | null): number | undefined {
  if (!value) return undefined
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : undefined
}

function spiceValue(minSpice?: number, maxSpice?: number): string {
  if (minSpice === 3 && maxSpice === undefined) return 'spicy'
  if (minSpice === 4 && maxSpice === undefined) return 'very_spicy'
  if (minSpice === 2 && maxSpice === 3) return 'medium'
  if (minSpice === undefined && maxSpice === 1) return 'mild'
  return 'any'
}

function formatNextOpening(value: string): string | null {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  const time = new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
  const dayKey = (input: Date) =>
    new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Kolkata',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(input)
  const day = dayKey(date) === dayKey(new Date()) ? 'today' : 'tomorrow'
  return `${day} at ${time} IST`
}

export function ExplorePage() {
  const { profile } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const [data, setData] = useState<SearchResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retryKey, setRetryKey] = useState(0)
  const [searchText, setSearchText] = useState(searchParams.get('query') ?? '')

  useEffect(() => {
    setSearchText(searchParams.get('query') ?? '')
  }, [searchParams])

  const params = useMemo<SearchParams>(() => {
    const get = (key: string) => searchParams.get(key)
    const spice = get('spice') ?? spiceValue(parseNumber(get('min_spice')), parseNumber(get('max_spice')))
    return {
      query: get('query') ?? undefined,
      cuisine: get('cuisine') ?? undefined,
      veg_only: get('veg_only') === 'true',
      max_price_inr: parseNumber(get('max_price_inr')),
      min_rating: parseNumber(get('min_rating')),
      max_eta_min: parseNumber(get('max_eta_min')),
      min_spice:
        spice === 'medium' ? 2 : spice === 'spicy' ? 3 : spice === 'very_spicy' ? 4 : undefined,
      max_spice: spice === 'mild' ? 1 : spice === 'medium' ? 3 : undefined,
      include_closed: get('include_closed') === 'true',
      limit: LIMIT,
      offset: parseNumber(get('offset')) ?? 0,
    }
  }, [searchParams])

  const queryKey = searchParams.toString()
  const profileKey = profile
    ? `${profile.user_id}|${profile.city}|${profile.diet}|${profile.allergens.join(',')}`
    : ''

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    restaurantsApi
      .search(params, controller.signal)
      .then((response) => {
        setData(response)
        setLoading(false)
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(userFacingError(caught))
        setLoading(false)
      })
    return () => controller.abort()
    // params derives from queryKey; profileKey changes when profile filters change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queryKey, profileKey, retryKey])

  // Refresh periodically so open/closed state follows the current local time.
  useEffect(() => {
    const timer = window.setInterval(() => setRetryKey((value) => value + 1), 60000)
    return () => window.clearInterval(timer)
  }, [])

  function updateParams(updates: Record<string, string | null>, resetOffset = true) {
    const next = new URLSearchParams(searchParams)
    for (const [key, value] of Object.entries(updates)) {
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
    }
    if (resetOffset) next.delete('offset')
    setSearchParams(next, { replace: true })
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    updateParams({ query: searchText.trim() || null })
  }

  function changeSpice(value: string) {
    updateParams({
      spice: value === 'any' ? null : value,
      min_spice: null,
      max_spice: null,
    })
  }

  const offset = params.offset ?? 0
  const hasFilters =
    Boolean(params.query) ||
    Boolean(params.cuisine) ||
    params.veg_only ||
    params.max_price_inr !== undefined ||
    params.min_rating !== undefined ||
    params.max_eta_min !== undefined ||
    params.min_spice !== undefined ||
    params.max_spice !== undefined ||
    Boolean(params.include_closed)

  function clearFilters() {
    setSearchText('')
    setSearchParams(new URLSearchParams(), { replace: true })
  }

  const currentSpice =
    searchParams.get('spice') ??
    spiceValue(params.min_spice, params.max_spice)

  const availability = data?.availability
  const cityHasNoRestaurants = Boolean(
    availability && availability.city_restaurant_count === 0,
  )
  const allMatchingClosed = Boolean(
    availability?.all_matching_closed && !params.include_closed && offset === 0,
  )
  const noMatchingRestaurants = Boolean(
    availability &&
      availability.matching_restaurant_count === 0 &&
      !cityHasNoRestaurants &&
      offset === 0,
  )
  const nextOpeningText =
    availability?.next_opening_at ? formatNextOpening(availability.next_opening_at) : null

  const includeClosedButton = !params.include_closed ? (
    <Button variant="secondary" onClick={() => updateParams({ include_closed: 'true' })}>
      Include closed restaurants
    </Button>
  ) : null
  const clearOrBackButton =
    hasFilters || offset > 0 ? (
      <Button
        variant="ghost"
        onClick={() => {
          if (offset > 0) updateParams({ offset: null })
          else clearFilters()
        }}
      >
        {offset > 0 ? 'Go back to first page' : 'Clear filters'}
      </Button>
    ) : null

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8">
      <div className="flex flex-col gap-2">
        <p className="section-eyebrow">Explore</p>
        <h1 className="text-3xl font-semibold sm:text-4xl">Find your next meal</h1>
        <p className="max-w-2xl text-sm text-muted">
          Search open restaurants in {profile?.city ?? 'your city'}. Every result is filtered on the
          server for your diet and declared allergens.
        </p>
      </div>

      {profile ? (
        <div className="mt-4 inline-flex flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-burgundy/15 bg-ivory/60 px-3 py-2 text-xs font-medium text-burgundy">
          <span className="font-bold">Profile applied:</span>
          <span>{dietLabel(profile.diet)}</span>
          <span aria-hidden="true">·</span>
          <span>
            {profile.allergens.length > 0
              ? `Allergens: ${profile.allergens.map(allergenLabel).join(', ')}`
              : 'No allergens declared'}
          </span>
        </div>
      ) : null}

      <div className="mt-5 grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="card h-fit p-4 lg:sticky lg:top-36" aria-label="Filter restaurants">
          <div className="flex items-center gap-2 border-b border-line pb-3">
            <SlidersHorizontal size={16} className="text-berry" aria-hidden="true" />
            <h2 className="font-display text-lg font-semibold">Filters</h2>
          </div>
          <form onSubmit={submitSearch} className="mt-4" role="search">
            <label htmlFor="explore-query" className="label">
              Search menu or restaurant
            </label>
            <div className="relative">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <input
                id="explore-query"
                type="search"
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Biryani, dosa, chaat..."
                className="input pl-9"
              />
            </div>
            <Button type="submit" size="sm" variant="secondary" className="mt-2 w-full">
              Apply search
            </Button>
          </form>

          <div className="mt-4 space-y-3.5">
            <div>
              <label htmlFor="filter-cuisine" className="label">
                Cuisine
              </label>
              <select
                id="filter-cuisine"
                className="input"
                value={params.cuisine ?? ''}
                onChange={(event) => updateParams({ cuisine: event.target.value || null })}
              >
                <option value="">All cuisines</option>
                {CUISINES.map((cuisine) => (
                  <option key={cuisine} value={cuisine}>
                    {cuisine}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="filter-spice" className="label">
                Spice level
              </label>
              <select
                id="filter-spice"
                className="input"
                value={currentSpice}
                onChange={(event) => changeSpice(event.target.value)}
              >
                <option value="any">Any spice level</option>
                <option value="mild">Mild (up to 1/5)</option>
                <option value="medium">Medium (2–3/5)</option>
                <option value="spicy">Spicy (3/5 and above)</option>
                <option value="very_spicy">Very spicy (4/5 and above)</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter-price" className="label">
                Max dish price
              </label>
              <select
                id="filter-price"
                className="input"
                value={params.max_price_inr !== undefined ? String(params.max_price_inr) : ''}
                onChange={(event) => updateParams({ max_price_inr: event.target.value || null })}
              >
                <option value="">Any price</option>
                <option value="200">Up to ₹200</option>
                <option value="300">Up to ₹300</option>
                <option value="400">Up to ₹400</option>
                <option value="500">Up to ₹500</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter-rating" className="label">
                Minimum rating
              </label>
              <select
                id="filter-rating"
                className="input"
                value={params.min_rating !== undefined ? String(params.min_rating) : ''}
                onChange={(event) => updateParams({ min_rating: event.target.value || null })}
              >
                <option value="">Any rating</option>
                <option value="3.5">3.5 and above</option>
                <option value="4">4.0 and above</option>
                <option value="4.5">4.5 and above</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter-eta" className="label">
                Max delivery time
              </label>
              <select
                id="filter-eta"
                className="input"
                value={params.max_eta_min !== undefined ? String(params.max_eta_min) : ''}
                onChange={(event) => updateParams({ max_eta_min: event.target.value || null })}
              >
                <option value="">Any ETA</option>
                <option value="30">Up to 30 min</option>
                <option value="45">Up to 45 min</option>
                <option value="60">Up to 60 min</option>
              </select>
            </div>

            <label className="flex items-start gap-2.5 text-sm font-medium">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 accent-magenta"
                checked={params.veg_only ?? false}
                onChange={(event) => updateParams({ veg_only: event.target.checked ? 'true' : null })}
              />
              <span>
                Veg dishes only
                <span className="block text-[11px] font-normal text-muted">
                  Your profile diet still applies on top.
                </span>
              </span>
            </label>

            <label className="flex items-start gap-2.5 text-sm font-medium">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 accent-magenta"
                checked={params.include_closed ?? false}
                onChange={(event) =>
                  updateParams({ include_closed: event.target.checked ? 'true' : null })
                }
              />
              <span>Include closed restaurants</span>
            </label>

            {hasFilters ? (
              <Button variant="ghost" size="sm" onClick={clearFilters} className="w-full">
                <RefreshCw size={13} aria-hidden="true" /> Clear all filters
              </Button>
            ) : null}
          </div>
        </aside>

        <section aria-label="Restaurant results">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Filter size={15} className="text-berry" aria-hidden="true" />
              {loading ? 'Searching…' : `${data?.results.length ?? 0} restaurants`}
              {!loading && offset > 0 ? (
                <span className="font-normal text-muted">· page starting at {offset + 1}</span>
              ) : null}
            </div>
            {data && (data.hidden_for_safety > 0 || data.hidden_unverified > 0) ? (
              <p className="text-xs font-medium text-muted">
                {data.hidden_for_safety} hidden for safety
                {data.hidden_unverified > 0 ? ` · ${data.hidden_unverified} unverified` : ''}
              </p>
            ) : null}
          </div>

          {error ? (
            <div className="mt-4">
              <ErrorState message={error} onRetry={() => setRetryKey((value) => value + 1)} />
            </div>
          ) : loading && !data ? (
            <div className="mt-4 grid gap-4 sm:grid-cols-2" aria-busy="true">
              {[0, 1, 2, 3].map((key) => (
                <div key={key} className="card overflow-hidden">
                  <div className="skeleton aspect-[16/9] w-full rounded-none" />
                  <div className="space-y-2 p-4">
                    <div className="skeleton h-5 w-2/3" />
                    <div className="skeleton h-3 w-1/2" />
                    <div className="skeleton h-3 w-3/4" />
                  </div>
                </div>
              ))}
            </div>
          ) : data && data.results.length === 0 ? (
            <div className="mt-4">
              {cityHasNoRestaurants ? (
                <EmptyState
                  icon={<SearchX size={22} aria-hidden="true" />}
                  title="No restaurants in this city yet"
                  message={`We do not have any restaurants listed in ${profile?.city ?? 'this city'} yet. Try another city in your profile.`}
                  action={
                    hasFilters || offset > 0 ? (
                      <div className="flex flex-wrap items-center justify-center gap-2">
                        {clearOrBackButton}
                      </div>
                    ) : undefined
                  }
                />
              ) : allMatchingClosed ? (
                <EmptyState
                  icon={<Clock size={22} aria-hidden="true" />}
                  title="Restaurants are currently closed. Please check back during restaurant operating hours."
                  message={
                    nextOpeningText
                      ? `Next opening: ${nextOpeningText}. You can still include closed restaurants to browse their menus.`
                      : 'No next opening time is available. You can include closed restaurants to browse their menus.'
                  }
                  action={
                    !params.include_closed || hasFilters || offset > 0 ? (
                      <div className="flex flex-wrap items-center justify-center gap-2">
                        {includeClosedButton}
                        {clearOrBackButton}
                      </div>
                    ) : undefined
                  }
                />
              ) : (
                <EmptyState
                  icon={<SearchX size={22} aria-hidden="true" />}
                  title={
                    availability && noMatchingRestaurants
                      ? 'No dishes match these filters'
                      : 'No restaurants match these filters'
                  }
                  message="Try a different dish, remove a filter or include closed restaurants. Your profile diet and allergens stay applied."
                  action={
                    !params.include_closed || hasFilters || offset > 0 ? (
                      <div className="flex flex-wrap items-center justify-center gap-2">
                        {includeClosedButton}
                        {clearOrBackButton}
                      </div>
                    ) : undefined
                  }
                />
              )}
            </div>
          ) : data ? (
            <>
              {offset > 0 ? (
                <div className="mt-4">
                  <InlineAlert tone="info">
                    You are viewing results after the first page. <button type="button" className="font-bold underline" onClick={() => updateParams({ offset: null })}>Back to first page</button>
                  </InlineAlert>
                </div>
              ) : null}
              <div className={`mt-4 grid gap-4 sm:grid-cols-2 ${loading ? 'opacity-60' : ''}`}>
                {data.results.map((restaurant) => (
                  <RestaurantCard key={restaurant.restaurant_id} restaurant={restaurant} />
                ))}
              </div>
              <div className="mt-6 flex items-center justify-between gap-3">
                <Button
                  variant="secondary"
                  disabled={offset === 0 || loading}
                  onClick={() => updateParams({ offset: String(Math.max(0, offset - LIMIT)) }, false)}
                >
                  Previous
                </Button>
                <Button
                  variant="secondary"
                  disabled={loading || (data?.results.length ?? 0) < LIMIT}
                  onClick={() => updateParams({ offset: String(offset + LIMIT) }, false)}
                >
                  Next page
                </Button>
              </div>
            </>
          ) : null}
        </section>
      </div>
    </div>
  )
}
