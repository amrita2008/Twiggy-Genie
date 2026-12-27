import { useState, type FormEvent } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  Compass,
  Home,
  MapPin,
  MessageCircle,
  Search,
  ShieldCheck,
  ShoppingBag,
  User as UserIcon,
  ReceiptText,
  Users,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useCart } from '../context/CartContext'
import { CITIES, allergenLabel, dietLabel } from '../lib/format'
import { userFacingError } from '../lib/api'
import { Logo } from './Logo'

const NAV_LINKS = [
  { to: '/', label: 'Home', end: true },
  { to: '/explore', label: 'Explore' },
  { to: '/#offers', label: 'Offers' },
  { to: '/genie', label: 'Genie' },
  { to: '/orders', label: 'Orders' },
  { to: '/group-order', label: 'Group order' },
  { to: '/settings', label: 'Settings' },
]

function navClass({ isActive }: { isActive: boolean }) {
  return `rounded-md px-3 py-2 text-sm font-semibold transition ${
    isActive ? 'bg-berry-soft text-berry' : 'text-ink/75 hover:bg-berry-soft/60 hover:text-berry'
  }`
}

export function Header() {
  const { status, user, profile, updateProfile } = useAuth()
  const { itemCount, openDrawer } = useCart()
  const navigate = useNavigate()
  const location = useLocation()
  const [query, setQuery] = useState('')
  const [savingCity, setSavingCity] = useState(false)
  const [cityError, setCityError] = useState<string | null>(null)

  const authenticated = status === 'authenticated'

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    const text = query.trim()
    navigate(text ? `/explore?query=${encodeURIComponent(text)}` : '/explore')
  }

  async function changeCity(city: string) {
    if (!city || city === profile?.city) return
    setSavingCity(true)
    setCityError(null)
    try {
      await updateProfile({ city })
    } catch (error) {
      setCityError(userFacingError(error))
    } finally {
      setSavingCity(false)
    }
  }

  function openCart() {
    if (authenticated) openDrawer()
    else navigate(`/login?next=${encodeURIComponent(location.pathname)}`)
  }

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-cream">
      <div className="mx-auto max-w-7xl px-4 sm:px-6">
        <div className="flex items-center gap-3 py-2.5">
          <Logo />
          <div className="hidden min-w-0 items-center lg:flex">
            {authenticated && profile ? (
              <div className="relative flex items-center gap-1.5 rounded-lg border border-line bg-white px-2.5 py-1.5">
                <MapPin size={15} className="shrink-0 text-magenta" aria-hidden="true" />
                <label htmlFor="city-select" className="sr-only">
                  Delivery city
                </label>
                <select
                  id="city-select"
                  value={profile.city}
                  disabled={savingCity}
                  onChange={(event) => void changeCity(event.target.value)}
                  className="max-w-[7.5rem] cursor-pointer bg-transparent text-xs font-bold text-ink outline-none"
                >
                  {CITIES.map((city) => (
                    <option key={city} value={city}>
                      {city}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <Link
                to={`/login?next=${encodeURIComponent(location.pathname)}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-white px-2.5 py-1.5 text-xs font-bold text-ink hover:border-berry/30"
              >
                <MapPin size={15} className="text-magenta" aria-hidden="true" /> Set delivery city
              </Link>
            )}
          </div>

          <form
            role="search"
            onSubmit={submitSearch}
            className="hidden min-w-0 flex-1 items-center md:flex md:max-w-xl"
          >
            <label htmlFor="header-search" className="sr-only">
              Search dishes or restaurants
            </label>
            <div className="relative w-full">
              <Search
                size={16}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <input
                id="header-search"
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search biryani, dosa, a restaurant..."
                className="input min-h-10 rounded-lg border-line bg-white pl-9 pr-3 text-sm"
              />
            </div>
          </form>

          <nav className="hidden items-center gap-0.5 md:flex" aria-label="Main navigation">
            {NAV_LINKS.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                end={link.end}
                className={({ isActive }) =>
                  navClass({ isActive: link.to === '/#offers' ? false : isActive })
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-1.5 md:gap-2">
            {authenticated ? (
              <>
                <Link
                  to="/settings"
                  className="hidden h-10 w-10 items-center justify-center rounded-full border border-berry/15 bg-berry-soft text-sm font-extrabold text-berry hover:border-berry/40 sm:flex"
                  aria-label="Settings and food preferences"
                  title={user?.email}
                >
                  {user?.email ? user.email.charAt(0).toUpperCase() : <UserIcon size={17} />}
                </Link>
                <button
                  type="button"
                  onClick={openCart}
                  className="relative flex h-10 w-10 items-center justify-center rounded-lg border border-berry/15 bg-white text-berry hover:bg-berry-soft"
                  aria-label={`Open cart, ${itemCount} ${itemCount === 1 ? 'item' : 'items'}`}
                >
                  <ShoppingBag size={19} aria-hidden="true" />
                  {itemCount > 0 ? (
                    <span className="absolute -right-1.5 -top-1.5 flex h-5 min-w-5 items-center justify-center rounded-full bg-magenta px-1 text-[10px] font-extrabold text-white">
                      {itemCount > 99 ? '99+' : itemCount}
                    </span>
                  ) : null}
                </button>
              </>
            ) : (
              <>
                <Link to="/login" className="btn-ghost btn-sm hidden sm:inline-flex">
                  Log in
                </Link>
                <Link to="/signup" className="btn-primary btn-sm">
                  Join
                </Link>
                <button
                  type="button"
                  onClick={openCart}
                  className="flex h-10 w-10 items-center justify-center rounded-lg border border-berry/15 bg-white text-berry"
                  aria-label="Cart, sign in required"
                >
                  <ShoppingBag size={19} aria-hidden="true" />
                </button>
              </>
            )}
          </div>
        </div>

        <form role="search" onSubmit={submitSearch} className="pb-2.5 md:hidden">
          <label htmlFor="mobile-search" className="sr-only">
            Search dishes or restaurants
          </label>
          <div className="relative">
            <Search
              size={16}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <input
              id="mobile-search"
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search dishes or restaurants"
              className="input min-h-10 bg-white pl-9 text-sm"
            />
          </div>
        </form>

        {!authenticated ? (
          <div className="flex items-center justify-between gap-3 border-t border-line py-2 text-xs md:hidden">
            <Link
              to={`/login?next=${encodeURIComponent(location.pathname)}`}
              className="inline-flex items-center gap-1 font-semibold text-berry"
            >
              <MapPin size={13} aria-hidden="true" /> Sign in to set your delivery city
            </Link>
          </div>
        ) : null}

        {authenticated && profile ? (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-berry/10 bg-berry-soft/55 px-0 py-1.5 text-[11px] font-medium text-berry">
            <ShieldCheck size={13} className="shrink-0" aria-hidden="true" />
            <span className="font-bold uppercase tracking-wide">Profile applied:</span>
            <span>{dietLabel(profile.diet)}</span>
            <span aria-hidden="true">·</span>
            <span>
              {profile.allergens.length > 0
                ? `Allergens: ${profile.allergens.map(allergenLabel).join(', ')}`
                : 'No allergens declared'}
            </span>
            <span aria-hidden="true">·</span>
            <span className="md:hidden">{profile.city}</span>
            <Link to="/settings" className="ml-auto font-bold underline decoration-berry/30 underline-offset-2">
              Edit
            </Link>
          </div>
        ) : null}
        {cityError ? (
          <p className="pb-1.5 text-xs font-medium text-danger" role="alert">
            {cityError}
          </p>
        ) : null}
      </div>
    </header>
  )
}

const MOBILE_NAV = [
  { to: '/', label: 'Home', icon: Home, end: true },
  { to: '/explore', label: 'Explore', icon: Compass },
  { to: '/genie', label: 'Genie', icon: MessageCircle, center: true },
  { to: '/orders', label: 'Orders', icon: ReceiptText },
  { to: '/group-order', label: 'Group', icon: Users },
]

export function MobileNav() {
  const { itemCount, openDrawer } = useCart()
  const { status } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  return (
    <nav
      className="safe-bottom fixed inset-x-0 bottom-0 z-30 border-t border-line bg-white md:hidden"
      aria-label="Mobile navigation"
    >
      <div className="mx-auto grid max-w-lg grid-cols-6 items-end px-1 pb-1 pt-1.5">
        {MOBILE_NAV.map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-lg px-1 text-[10px] font-bold ${
                  item.center
                    ? isActive
                      ? 'text-magenta'
                      : 'text-berry'
                    : isActive
                      ? 'text-magenta'
                      : 'text-muted'
                }`
              }
            >
              <span
                className={
                  item.center
                    ? 'flex h-9 w-9 -translate-y-2 items-center justify-center rounded-full bg-berry text-white shadow-card'
                    : ''
                }
              >
                <Icon size={item.center ? 18 : 20} aria-hidden="true" />
              </span>
              <span className={item.center ? '-translate-y-2' : ''}>{item.label}</span>
            </NavLink>
          )
        })}
        <button
          type="button"
          onClick={() => {
            if (status === 'authenticated') openDrawer()
            else navigate(`/login?next=${encodeURIComponent(location.pathname)}`)
          }}
          className="relative flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-lg px-1 text-[10px] font-bold text-muted"
        >
          <span className="relative">
            <ShoppingBag size={20} aria-hidden="true" />
            {itemCount > 0 ? (
              <span className="absolute -right-2.5 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-magenta px-1 text-[9px] font-extrabold text-white">
                {itemCount > 99 ? '99+' : itemCount}
              </span>
            ) : null}
          </span>
          <span>Cart</span>
        </button>
      </div>
    </nav>
  )
}
