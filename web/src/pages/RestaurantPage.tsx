import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { ArrowLeft, Clock, Search, ShieldCheck, UtensilsCrossed } from 'lucide-react'
import { restaurantsApi, userFacingError } from '../lib/api'
import { cuisineImage } from '../lib/foodArt'
import type { MenuResponse } from '../types/api'
import { DishCard } from '../components/DishCard'
import { FoodArt } from '../components/FoodArt'
import { EmptyState, ErrorState, InlineAlert } from '../components/States'

type MenuLocationState = { cuisine?: string } | null

export function RestaurantPage() {
  const { restaurantId = '' } = useParams()
  const location = useLocation()
  const state = location.state as MenuLocationState
  const [data, setData] = useState<MenuResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notFound, setNotFound] = useState(false)
  const [retryKey, setRetryKey] = useState(0)
  const [menuSearch, setMenuSearch] = useState('')
  const [kindFilter, setKindFilter] = useState<'all' | 'veg' | 'egg' | 'nonveg'>('all')

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    setNotFound(false)
    restaurantsApi
      .menu(restaurantId, controller.signal)
      .then((response) => {
        setData(response)
        setLoading(false)
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        const code = (caught as { code?: string }).code
        if (code === 'NOT_FOUND') setNotFound(true)
        else setError(userFacingError(caught))
        setLoading(false)
      })
    return () => controller.abort()
  }, [restaurantId, retryKey])

  const filteredDishes = useMemo(() => {
    if (!data) return []
    const text = menuSearch.trim().toLowerCase()
    return data.dishes.filter((dish) => {
      if (kindFilter !== 'all' && dish.kind !== kindFilter) return false
      if (text && !dish.name.toLowerCase().includes(text)) return false
      return true
    })
  }, [data, menuSearch, kindFilter])

  if (loading && !data) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6" aria-busy="true">
        <div className="card overflow-hidden">
          <div className="skeleton aspect-[21/8] w-full rounded-none" />
          <div className="space-y-3 p-6">
            <div className="skeleton h-8 w-1/2" />
            <div className="skeleton h-4 w-1/3" />
          </div>
        </div>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((key) => (
            <div key={key} className="card overflow-hidden">
              <div className="skeleton aspect-[4/3] w-full rounded-none" />
              <div className="space-y-2 p-4">
                <div className="skeleton h-5 w-2/3" />
                <div className="skeleton h-3 w-1/2" />
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  if (notFound) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <EmptyState
          icon={<UtensilsCrossed size={22} aria-hidden="true" />}
          title="Restaurant not found"
          message="This restaurant is not available. It may have moved or the link may be wrong."
          action={
            <Link to="/explore" className="btn-primary">
              Explore restaurants
            </Link>
          }
        />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <ErrorState
          message={error ?? 'Could not load this menu.'}
          onRetry={() => setRetryKey((value) => value + 1)}
        />
      </div>
    )
  }

  const { restaurant } = data
  const cuisine = state?.cuisine

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <Link
        to="/explore"
        className="inline-flex items-center gap-1.5 text-sm font-bold text-berry hover:underline"
      >
        <ArrowLeft size={15} aria-hidden="true" /> Back to explore
      </Link>

      <section className="card mt-3 overflow-hidden">
        <div className="grid md:grid-cols-[1.05fr_0.95fr]">
          <div className="flex flex-col justify-center p-6 sm:p-8">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-md px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider ${
                  restaurant.is_open ? 'bg-emerald-50 text-success' : 'bg-rose-50 text-danger'
                }`}
              >
                {restaurant.is_open ? 'Open now' : 'Closed'}
              </span>
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-muted">
                <Clock size={13} aria-hidden="true" /> {restaurant.eta_min} min estimated
              </span>
            </div>
            <h1 className="mt-3 font-display text-3xl font-semibold sm:text-4xl">
              {restaurant.name}
            </h1>
            {restaurant.description_clean ? (
              <p className="mt-2 max-w-lg text-sm leading-relaxed text-muted">
                {restaurant.description_clean}
              </p>
            ) : null}
            <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-medium text-muted">
              <span className="inline-flex items-center gap-1 text-berry">
                <ShieldCheck size={14} aria-hidden="true" /> Safe menu for your profile
              </span>
              <span>{data.dishes.length} dishes shown</span>
            </div>
          </div>
          <FoodArt
            src={cuisineImage(cuisine)}
            alt={`Illustrative ${cuisine ?? 'Indian'} food`}
            className="min-h-[190px] md:min-h-[240px]"
            showBadge={false}
          />
        </div>
      </section>

      {!restaurant.is_open ? (
        <div className="mt-4">
          <InlineAlert tone="warning">
            This restaurant is closed right now. You can browse the menu, but items cannot be added
            until it opens.
          </InlineAlert>
        </div>
      ) : null}

      {data.hidden_for_safety > 0 || data.hidden_unverified > 0 ? (
        <div className="mt-4">
          <InlineAlert tone="info">
            {data.hidden_for_safety} {data.hidden_for_safety === 1 ? 'dish is' : 'dishes are'} hidden
            from this menu to match your diet and declared allergens
            {data.hidden_unverified > 0
              ? `. ${data.hidden_unverified} ${data.hidden_unverified === 1 ? 'dish has' : 'dishes have'} unverified allergen data and are treated as unknown.`
              : '.'}
          </InlineAlert>
        </div>
      ) : null}

      <section className="mt-7" aria-labelledby="menu-heading">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="section-eyebrow">Menu</p>
            <h2 id="menu-heading" className="section-heading mt-1">
              Good things on the menu
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <label htmlFor="menu-search" className="sr-only">
                Search this menu
              </label>
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <input
                id="menu-search"
                type="search"
                value={menuSearch}
                onChange={(event) => setMenuSearch(event.target.value)}
                placeholder="Search this menu"
                className="input min-h-10 w-48 pl-9 text-sm"
              />
            </div>
            <div className="inline-flex rounded-lg border border-line bg-white p-0.5" role="group" aria-label="Filter dishes by kind">
              {(['all', 'veg', 'egg', 'nonveg'] as const).map((kind) => (
                <button
                  key={kind}
                  type="button"
                  onClick={() => setKindFilter(kind)}
                  aria-pressed={kindFilter === kind}
                  className={`rounded-md px-2.5 py-1.5 text-xs font-bold transition ${
                    kindFilter === kind ? 'bg-berry text-white' : 'text-muted hover:text-berry'
                  }`}
                >
                  {kind === 'all' ? 'All' : kind === 'veg' ? 'Veg' : kind === 'egg' ? 'Egg' : 'Non-veg'}
                </button>
              ))}
            </div>
          </div>
        </div>

        {filteredDishes.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              icon={<UtensilsCrossed size={22} aria-hidden="true" />}
              title="No dishes match"
              message="Try a different search or clear the local menu filter. The full safe menu is still available."
            />
          </div>
        ) : (
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filteredDishes.map((dish) => (
              <DishCard key={dish.dish_id} dish={dish} cuisine={cuisine} />
            ))}
          </div>
        )}
        <p className="mt-4 text-xs text-muted">
          Local search and kind tabs only narrow this safe menu. Allergen and diet checks still run
          again when an item is added to your cart.
        </p>
      </section>
    </div>
  )
}
