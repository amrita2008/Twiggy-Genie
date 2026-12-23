import { Link } from 'react-router-dom'
import { ArrowUpRight, Clock, MapPin, Star } from 'lucide-react'
import type { RestaurantResult } from '../types/api'
import { cuisineImage } from '../lib/foodArt'
import { formatInr } from '../lib/format'
import { FoodArt } from './FoodArt'

export function RestaurantCard({ restaurant }: { restaurant: RestaurantResult }) {
  const primaryCuisine = restaurant.cuisines[0]
  return (
    <article className="card group overflow-hidden transition duration-200 hover:-translate-y-0.5 hover:border-berry/25 hover:shadow-lift">
      <Link
        to={`/restaurant/${restaurant.restaurant_id}`}
        state={{ cuisine: primaryCuisine }}
        className="block focus:outline-none"
      >
        <div className="relative">
          <FoodArt
            src={cuisineImage(primaryCuisine)}
            alt={`Illustrative ${primaryCuisine ?? 'Indian'} food`}
            className="aspect-[16/9] w-full"
            imageClassName="transition duration-500 group-hover:scale-[1.03]"
          />
          <span
            className={`absolute left-3 top-3 rounded-md px-2 py-1 text-[10px] font-extrabold uppercase tracking-wider ${
              restaurant.is_open
                ? 'bg-white/95 text-success'
                : 'bg-ink/85 text-white'
            }`}
          >
            {restaurant.is_open ? 'Open now' : 'Closed'}
          </span>
        </div>
        <div className="p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 className="truncate font-display text-xl font-semibold leading-tight">
                {restaurant.name}
              </h3>
              <p className="mt-0.5 truncate text-xs font-medium text-muted">
                {restaurant.cuisines.join(' · ')}
              </p>
            </div>
            <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-line text-muted transition group-hover:border-magenta group-hover:text-magenta">
              <ArrowUpRight size={15} aria-hidden="true" />
            </span>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold text-ink">
            {restaurant.rating !== null ? (
              <span className="inline-flex items-center gap-1">
                <Star size={13} className="fill-amber-400 text-amber-400" aria-hidden="true" />
                {restaurant.rating.toFixed(1)}
              </span>
            ) : null}
            <span className="inline-flex items-center gap-1 text-muted">
              <Clock size={13} aria-hidden="true" /> {restaurant.eta_min} min
            </span>
            <span className="inline-flex items-center gap-1 text-muted">
              <MapPin size={13} aria-hidden="true" /> {restaurant.distance_km.toFixed(1)} km
            </span>
          </div>
          {restaurant.matching_dishes.length > 0 ? (
            <ul className="mt-3 space-y-1 border-t border-line/80 pt-3 text-xs text-muted">
              {restaurant.matching_dishes.slice(0, 2).map((dish) => (
                <li key={dish.dish_id} className="flex items-center justify-between gap-2">
                  <span className="truncate">{dish.name}</span>
                  <span className="shrink-0 font-semibold text-ink">{formatInr(dish.price_inr)}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </Link>
    </article>
  )
}
