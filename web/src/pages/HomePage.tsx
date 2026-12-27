import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  ChefHat,
  Clock,
  Compass,
  Flame,
  Leaf,
  ShieldCheck,
  Sparkles,
  Star,
  Utensils,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { restaurantsApi, userFacingError } from '../lib/api'
import { CUISINES, allergenLabel, dietLabel } from '../lib/format'
import { cuisineImage, dishImage } from '../lib/foodArt'
import type { DishBrief, SearchResponse } from '../types/api'
import { AddToCartButton } from '../components/AddToCartButton'
import { RestaurantCard } from '../components/RestaurantCard'
import { Button } from '../components/Button'
import { EmptyState, ErrorState, InlineAlert } from '../components/States'

const OFFERS = [
  {
    label: "Today's picks",
    note: 'Open restaurants in your city',
    to: '/explore',
    image: '/images/thali.jpg',
  },
  {
    label: 'Something spicy',
    note: 'Spice level 3 and above',
    to: '/explore?min_spice=3',
    image: '/images/biryani.jpg',
  },
  {
    label: 'Comfort food',
    note: 'Creamy curries and breads',
    to: '/explore?cuisine=North%20Indian',
    image: '/images/north-indian.jpg',
  },
  {
    label: 'Worth sharing',
    note: 'Dishes up to ₹250',
    to: '/explore?max_price_inr=250',
    image: '/images/street-food.jpg',
  },
  {
    label: 'Fresh finds',
    note: 'Rated 4.0 and above',
    to: '/explore?min_rating=4',
    image: '/images/healthy.jpg',
  },
  {
    label: 'Sweet finish',
    note: 'Dessert menus',
    to: '/explore?cuisine=Desserts',
    image: '/images/desserts.jpg',
  },
]

interface PopularDish {
  dish: DishBrief
  restaurantName: string
  cuisine: string
}

export function HomePage() {
  const { status, profile } = useAuth()
  const authenticated = status === 'authenticated'
  const [data, setData] = useState<SearchResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [retryKey, setRetryKey] = useState(0)
  const profileKey = profile
    ? `${profile.user_id}|${profile.city}|${profile.diet}|${profile.allergens.join(',')}`
    : ''

  useEffect(() => {
    if (!authenticated) {
      setData(null)
      setLoading(false)
      setError(null)
      return
    }
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    restaurantsApi
      .search({ limit: 12 }, controller.signal)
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
  }, [authenticated, profileKey, retryKey])

  const popularDishes = useMemo<PopularDish[]>(() => {
    if (!data) return []
    const seen = new Set<string>()
    const items: PopularDish[] = []
    for (const restaurant of data.results) {
      for (const dish of restaurant.matching_dishes) {
        if (seen.has(dish.dish_id)) continue
        seen.add(dish.dish_id)
        items.push({
          dish,
          restaurantName: restaurant.name,
          cuisine: restaurant.cuisines[0] ?? '',
        })
        if (items.length >= 8) return items
      }
    }
    return items
  }, [data])

  return (
    <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6 sm:py-6">
      <section className="overflow-hidden rounded-3xl bg-burgundy-deep text-ivory shadow-lift">
        <div className="grid lg:grid-cols-[1.02fr_0.98fr]">
          <div className="flex flex-col justify-center px-6 py-10 sm:px-10 sm:py-14 lg:px-14">
            <p className="inline-flex items-center gap-2 text-[11px] font-extrabold uppercase tracking-[0.22em] text-coral">
              <Utensils size={14} aria-hidden="true" />
              {profile ? `Indian food in ${profile.city}` : 'Indian food, made easy'}
            </p>
            <h1 className="mt-4 max-w-xl text-balance font-display text-[2.65rem] font-semibold leading-[1.02] tracking-[-0.035em] text-cream sm:text-6xl xl:text-[4.15rem]">
              Good food.
              <br />
              <span className="italic text-coral">Better moods.</span>
            </h1>
            <p className="mt-4 max-w-md text-base leading-relaxed text-cream/80 sm:text-lg">
              Find something delicious for today.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link to="/explore" className="btn-primary btn-lg">
                Explore food <ArrowRight size={17} aria-hidden="true" />
              </Link>
              <Link
                to="/genie"
                className="btn inline-flex min-h-12 items-center justify-center gap-2 rounded-lg border border-cream/30 px-5 py-3 text-base font-semibold text-cream hover:bg-cream/10"
              >
                <Sparkles size={17} aria-hidden="true" /> Ask Genie
              </Link>
            </div>
            {authenticated && profile ? (
              <p className="mt-5 inline-flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-cream/75">
                <ShieldCheck size={14} className="text-coral" aria-hidden="true" />
                Menu results apply your profile: {dietLabel(profile.diet)}
                {profile.allergens.length > 0
                  ? ` · Allergens: ${profile.allergens.map(allergenLabel).join(', ')}`
                  : ' · No allergens declared'}
              </p>
            ) : (
              <p className="mt-5 text-xs leading-relaxed text-cream/70">
                Sign in to set your city, diet and allergens. Every menu and cart check uses your profile.
              </p>
            )}
          </div>
          <div className="relative min-h-[230px] sm:min-h-[320px] lg:min-h-[430px]">
            <img
              src="/images/hero.jpg"
              alt="A generous Indian thali with curries, breads, rice and sides"
              className="absolute inset-0 h-full w-full object-cover"
            />
            <div className="absolute inset-0 bg-gradient-to-r from-wine/45 via-transparent to-transparent lg:from-wine/30" />
          </div>
        </div>
      </section>

      <section id="offers" className="mt-10 scroll-mt-32 sm:mt-12" aria-labelledby="offers-heading">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="section-eyebrow">Quick picks</p>
            <h2 id="offers-heading" className="section-heading mt-1">
              Pick a craving
            </h2>
          </div>
          <Link to="/explore" className="hidden items-center gap-1 text-sm font-bold text-berry hover:underline sm:inline-flex">
            See all food <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
        <div className="no-scrollbar -mx-4 mt-4 flex snap-x gap-3 overflow-x-auto px-4 pb-2 sm:mx-0 sm:px-0">
          {OFFERS.map((offer) => (
            <Link
              key={offer.label}
              to={offer.to}
              className="group w-[210px] shrink-0 snap-start overflow-hidden rounded-2xl border border-line bg-white shadow-card transition hover:-translate-y-0.5 hover:border-burgundy/25 sm:w-[235px]"
            >
              <div className="relative aspect-[16/10] overflow-hidden bg-ivory">
                <img
                  src={offer.image}
                  alt={`Illustrative food for ${offer.label}`}
                  loading="lazy"
                  className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.04]"
                />
                <span className="absolute bottom-1.5 right-1.5 rounded bg-ink/65 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-white">
                  Illustrative
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 px-3.5 py-3">
                <div>
                  <p className="font-display text-lg font-semibold leading-tight">{offer.label}</p>
                  <p className="mt-0.5 text-[11px] font-medium text-muted">{offer.note}</p>
                </div>
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-berry-soft text-berry transition group-hover:bg-magenta group-hover:text-white">
                  <ArrowRight size={14} aria-hidden="true" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <section className="mt-10" aria-labelledby="categories-heading">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="section-eyebrow">Browse by cuisine</p>
            <h2 id="categories-heading" className="section-heading mt-1">
              What sounds good?
            </h2>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {CUISINES.map((cuisine) => (
            <Link
              key={cuisine}
              to={`/explore?cuisine=${encodeURIComponent(cuisine)}`}
              className="group relative overflow-hidden rounded-2xl border border-line bg-white shadow-card"
            >
              <div className="aspect-[4/3] overflow-hidden">
                <img
                  src={cuisineImage(cuisine)}
                  alt={`Illustrative ${cuisine} food`}
                  loading="lazy"
                  className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.05]"
                />
              </div>
              <div className="absolute inset-0 bg-gradient-to-t from-ink/85 via-ink/15 to-transparent" />
              <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-2 p-3">
                <span className="font-display text-base font-semibold text-white sm:text-lg">
                  {cuisine}
                </span>
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-white/90 text-berry opacity-0 transition group-hover:opacity-100">
                  <ArrowRight size={13} aria-hidden="true" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <section className="mt-10 scroll-mt-32 sm:mt-12" aria-labelledby="restaurants-heading">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="section-eyebrow">Near you</p>
            <h2 id="restaurants-heading" className="section-heading mt-1">
              Good food in {profile?.city ?? 'your city'}
            </h2>
            {data && (data.hidden_for_safety > 0 || data.hidden_unverified > 0) ? (
              <p className="mt-1.5 text-xs font-medium text-muted">
                {data.hidden_for_safety} {data.hidden_for_safety === 1 ? 'dish is' : 'dishes are'} hidden
                for your diet and allergens
                {data.hidden_unverified > 0
                  ? ` (${data.hidden_unverified} with unverified allergen data)`
                  : ''}
                .
              </p>
            ) : null}
          </div>
          {authenticated ? (
            <Link to="/explore" className="inline-flex items-center gap-1 text-sm font-bold text-berry hover:underline">
              See all <ArrowRight size={14} aria-hidden="true" />
            </Link>
          ) : null}
        </div>

        {status === 'loading' ? (
          <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
            {[0, 1, 2].map((key) => (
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
        ) : !authenticated ? (
          <div className="card mt-5 grid items-center gap-5 overflow-hidden p-6 sm:grid-cols-[auto_1fr_auto] sm:p-8">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-berry-soft text-berry">
              <Compass size={24} aria-hidden="true" />
            </span>
            <div>
              <h3 className="font-display text-2xl font-semibold">Sign in to see real menus near you</h3>
              <p className="mt-1 max-w-xl text-sm text-muted">
                Twiggy Genie applies your city, diet and declared allergens to every search, menu and cart check. Create an account to start ordering.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link to="/login" className="btn-secondary">
                Log in
              </Link>
              <Link to="/signup" className="btn-primary">
                Create account
              </Link>
            </div>
          </div>
        ) : loading && !data ? (
          <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
            {[0, 1, 2, 3, 4, 5].map((key) => (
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
        ) : error ? (
          <div className="mt-5">
            <ErrorState message={error} onRetry={() => setRetryKey((value) => value + 1)} />
          </div>
        ) : data && data.results.length === 0 ? (
          <div className="mt-5">
            <EmptyState
              icon={<ChefHat size={22} aria-hidden="true" />}
              title={
                data.availability?.all_matching_closed
                  ? 'Restaurants are currently closed. Please check back during restaurant operating hours.'
                  : 'No open restaurants found'
              }
              message={
                data.availability?.all_matching_closed
                  ? 'Restaurants in your city are closed right now. You can still show closed restaurants to browse their menus.'
                  : `No restaurants in ${profile?.city ?? 'your city'} match your profile right now. You can check closed restaurants or update your profile.`
              }
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Link to="/explore?include_closed=true" className="btn-secondary">
                    Show closed restaurants
                  </Link>
                  <Link to="/settings" className="btn-ghost">
                    Review preferences
                  </Link>
                </div>
              }
            />
          </div>
        ) : data ? (
          <>
            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {data.results.slice(0, 6).map((restaurant) => (
                <RestaurantCard key={restaurant.restaurant_id} restaurant={restaurant} />
              ))}
            </div>
            {popularDishes.length > 0 ? (
              <div className="mt-10">
                <div className="flex items-end justify-between gap-4">
                  <div>
                    <p className="section-eyebrow">From today's menus</p>
                    <h3 className="mt-1 font-display text-2xl font-semibold">Dishes to try today</h3>
                  </div>
                </div>
                <div className="no-scrollbar -mx-4 mt-4 flex snap-x gap-4 overflow-x-auto px-4 pb-3 sm:mx-0 sm:px-0">
                  {popularDishes.map(({ dish, restaurantName, cuisine }) => (
                    <article
                      key={dish.dish_id}
                      className="card flex w-[265px] shrink-0 snap-start flex-col overflow-hidden sm:w-[285px]"
                    >
                      <div className="relative aspect-[16/10] overflow-hidden bg-ivory">
                        <img
                          src={dishImage(dish.name, dish.kind, cuisine)}
                          alt={`Illustrative image for ${dish.name}`}
                          loading="lazy"
                          className="h-full w-full object-cover"
                        />
                        <span className="absolute bottom-1.5 right-1.5 rounded bg-ink/65 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-white">
                          Illustrative
                        </span>
                      </div>
                      <div className="flex flex-1 flex-col p-3.5">
                        <div className="flex items-start justify-between gap-2">
                          <h4 className="font-display text-base font-semibold leading-snug">
                            {dish.name}
                          </h4>
                          <span className="shrink-0 text-sm font-extrabold text-berry">
                            ₹{dish.price_inr}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate text-[11px] font-medium text-muted">
                          {restaurantName}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted">
                          <span className="inline-flex items-center gap-1">
                            <Flame size={11} className="text-coral" aria-hidden="true" /> Spice{' '}
                            {dish.spice_level}/5
                          </span>
                          {dish.vegan_compatible === true ? (
                            <span className="inline-flex items-center gap-1 text-success">
                              <Leaf size={11} aria-hidden="true" /> Vegan compatible
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-auto pt-3">
                          <AddToCartButton dishId={dish.dish_id} dishName={dish.name} compact />
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
          </>
        ) : null}

        {status === 'authenticated' && error ? (
          <div className="mt-4">
            <InlineAlert tone="warning">
              Some sections could not refresh. <Button size="sm" variant="ghost" onClick={() => setRetryKey((value) => value + 1)}>Retry</Button>
            </InlineAlert>
          </div>
        ) : null}
      </section>

      <section className="mt-12 grid gap-4 sm:grid-cols-3">
        {[{
          icon: ShieldCheck,
          title: 'Your safety rules run first',
          text: 'Diet and declared allergens filter every search, menu and cart check in the backend.',
        }, {
          icon: Star,
          title: 'Real menu details',
          text: 'Prices, ratings, spice levels and allergen data come from the live restaurant dataset.',
        }, {
          icon: Clock,
          title: 'Clear order confirmation',
          text: 'See the full summary and total before approving. High-value orders need two confirmations.',
        }].map((item) => {
          const Icon = item.icon
          return (
            <div key={item.title} className="card p-5">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-berry-soft text-berry">
                <Icon size={19} aria-hidden="true" />
              </span>
              <h3 className="mt-3 font-display text-lg font-semibold">{item.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-muted">{item.text}</p>
            </div>
          )
        })}
      </section>
      {status === 'authenticated' && error ? (
        <div className="mt-4">
          <InlineAlert tone="warning">
            Some sections could not refresh. <Button size="sm" variant="ghost" onClick={() => setRetryKey((value) => value + 1)}>Retry</Button>
          </InlineAlert>
        </div>
      ) : null}

      <section className="mt-12 border-t border-line pt-10" aria-labelledby="features-heading">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="section-eyebrow">Explore more</p>
            <h2 id="features-heading" className="section-heading mt-1">
              Discover Twiggy Genie
            </h2>
          </div>
        </div>
        <div className="mt-6 grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
          <FeatureLink title="Explore Restaurants" description="Browse real menus with dish cards and dietary badges." to="/explore" />
          <FeatureLink title="AI Genie" description="Get dish suggestions and build your cart with approval." to="/genie" />
          <FeatureLink title="Voice Ordering" description="Speak your order with animated listening." to="/" />
          <FeatureLink title="Group Ordering" description="Collaborative carts with shared participants." to="/group-order" />
          <FeatureLink title="Personalized Picks" description="Diet and allergens filter every search." to="/" />
          <FeatureLink title="Dietary Preferences" description="Safety filters across all menus and carts." to="/settings" />
          <FeatureLink title="Order Tracking" description="Track orders from prep to delivery." to="/orders" />
          <FeatureLink title="User Settings" description="Update city, diet and allergens." to="/settings" />
        </div>
      </section>
    </div>
  )
}

function FeatureLink({ title, description, to }: { title: string; description: string; to: string }) {
  return (
    <Link
      to={to}
      className="group block border-b border-line/60 pb-3 transition hover:border-burgundy/40"
    >
      <h3 className="font-display text-base font-semibold text-ink transition group-hover:text-burgundy">
        {title}
      </h3>
      <p className="mt-0.5 text-xs leading-relaxed text-muted">{description}</p>
    </Link>
  )
}
