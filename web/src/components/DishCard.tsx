import { Flame, Leaf, ShieldAlert, ShieldCheck } from 'lucide-react'
import type { DishBrief } from '../types/api'
import { allergenLabel, formatInr } from '../lib/format'
import { dishImage } from '../lib/foodArt'
import { AddToCartButton } from './AddToCartButton'
import { FoodArt } from './FoodArt'

export function KindMark({ kind }: { kind: string }) {
  const color =
    kind === 'veg' ? 'border-emerald-600 text-emerald-600' : kind === 'egg' ? 'border-amber-500 text-amber-500' : 'border-red-700 text-red-700'
  return (
    <span
      role="img"
      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border-[1.5px] ${color}`}
      title={kind === 'veg' ? 'Vegetarian' : kind === 'egg' ? 'Contains egg' : 'Non-vegetarian'}
      aria-label={kind === 'veg' ? 'Vegetarian' : kind === 'egg' ? 'Contains egg' : 'Non-vegetarian'}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${kind === 'veg' ? 'bg-emerald-600' : kind === 'egg' ? 'bg-amber-500' : 'bg-red-700'}`} />
    </span>
  )
}

function SpiceMeter({ level }: { level: number }) {
  if (level <= 0) return <span className="text-xs font-medium text-muted">Not spicy</span>
  return (
    <span className="inline-flex items-center gap-1 text-xs font-semibold text-warning" title={`Spice level ${level} of 5`}>
      <Flame size={13} className="text-coral" aria-hidden="true" />
      Spice {level}/5
    </span>
  )
}

export function DishCard({
  dish,
  cuisine,
  showDescription = true,
}: {
  dish: DishBrief
  cuisine?: string
  showDescription?: boolean
}) {
  const allergensVerified = dish.allergen_info === 'verified'
  return (
    <article className="card flex h-full flex-col overflow-hidden">
      <div className="relative">
        <FoodArt
          src={dishImage(dish.name, dish.kind, cuisine)}
          alt={`Illustrative image for ${dish.name}`}
          className="aspect-[4/3] w-full"
        />
        <div className="absolute left-3 top-3 rounded-md bg-white/95 px-2 py-1">
          <KindMark kind={dish.kind} />
        </div>
      </div>
      <div className="flex flex-1 flex-col p-4">
        <div className="flex items-start justify-between gap-3">
          <h3 className="font-display text-lg font-semibold leading-snug">{dish.name}</h3>
          <span className="shrink-0 rounded-md bg-berry-soft px-2 py-1 text-sm font-extrabold text-berry">
            {formatInr(dish.price_inr)}
          </span>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          <SpiceMeter level={dish.spice_level} />
          {dish.jain_friendly ? (
            <span className="text-xs font-medium text-muted">Jain friendly</span>
          ) : null}
          {dish.vegan_compatible === true ? (
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-success">
              <Leaf size={12} aria-hidden="true" /> Vegan compatible
            </span>
          ) : dish.vegan_compatible === null ? (
            <span className="text-xs font-medium text-muted">Vegan status unknown</span>
          ) : null}
        </div>
        {showDescription && dish.description_clean ? (
          <p className="mt-2 line-clamp-2 text-xs leading-relaxed text-muted">{dish.description_clean}</p>
        ) : null}
        <div className="mt-3 text-xs leading-relaxed">
          {allergensVerified ? (
            <div className="flex items-start gap-1.5 text-muted">
              <ShieldCheck size={14} className="mt-0.5 shrink-0 text-success" aria-hidden="true" />
              <span>
                {dish.allergens && dish.allergens.length > 0
                  ? `Contains: ${dish.allergens.map(allergenLabel).join(', ')}`
                  : 'No declared allergens'}
              </span>
            </div>
          ) : (
            <div className="flex items-start gap-1.5 font-medium text-warning">
              <ShieldAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>Allergen data unverified. Treat as unknown.</span>
            </div>
          )}
        </div>
        <div className="mt-auto pt-4">
          <AddToCartButton dishId={dish.dish_id} dishName={dish.name} />
        </div>
      </div>
    </article>
  )
}
