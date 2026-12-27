import { Link } from 'react-router-dom'
import { Logo } from './Logo'

export function Footer() {
  return (
    <footer className="mt-16 border-t border-line bg-white">
      <div className="mx-auto grid max-w-7xl gap-8 px-4 py-10 sm:px-6 md:grid-cols-[1.2fr_1fr_1fr]">
        <div>
          <Logo />
          <p className="mt-3 max-w-sm text-sm leading-relaxed text-muted">
            Good food for today. Browse real menu items, see safety details for your profile, and
            order with Genie when you want a hand.
          </p>
        </div>
        <div>
          <p className="text-xs font-extrabold uppercase tracking-wider text-berry">Explore</p>
          <ul className="mt-3 space-y-2 text-sm text-muted">
            <li>
              <Link to="/explore" className="hover:text-berry">
                All restaurants
              </Link>
            </li>
            <li>
              <Link to="/explore?min_spice=3" className="hover:text-berry">
                Something spicy
              </Link>
            </li>
            <li>
              <Link to="/genie" className="hover:text-berry">
                Ask Genie
              </Link>
            </li>
            <li>
              <Link to="/orders" className="hover:text-berry">
                Your orders
              </Link>
            </li>
          </ul>
        </div>
        <div>
          <p className="text-xs font-extrabold uppercase tracking-wider text-berry">Your account</p>
          <ul className="mt-3 space-y-2 text-sm text-muted">
            <li>
              <Link to="/settings" className="hover:text-berry">
                Settings and food preferences
              </Link>
            </li>
            <li>
              <Link to="/cart" className="hover:text-berry">
                Cart
              </Link>
            </li>
            <li>
              <Link to="/credits" className="hover:text-berry">
                Image credits
              </Link>
            </li>
          </ul>
        </div>
      </div>
      <div className="border-t border-line py-4">
        <div className="mx-auto flex max-w-7xl flex-col gap-1 px-4 text-xs text-muted sm:px-6 md:flex-row md:items-center md:justify-between">
          <p>Twiggy Genie · Food discovery and ordering</p>
          <p>Food photos are illustrative and credited on the image credits page.</p>
        </div>
      </div>
    </footer>
  )
}
