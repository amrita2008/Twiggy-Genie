import { Leaf, ShieldAlert, ShieldCheck } from 'lucide-react'
import { allergenLabel } from '../lib/format'
import type { DishBrief } from '../types/api'

interface DietaryBadgeProps {
  dish: DishBrief
  showAllergens?: boolean
  compact?: boolean
}

export function DietaryBadge({ dish, showAllergens = true, compact = false }: DietaryBadgeProps) {
  const allergensVerified = dish.allergen_info === 'verified'
  const allergens = dish.allergens ?? []

  return (
    <div className={`flex flex-wrap items-center gap-1.5 ${compact ? 'text-[10px]' : 'text-xs'}`}>
      {/* Kind badge */}
      <span
        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${
          dish.kind === 'veg'
            ? 'bg-emerald-50 text-emerald-700'
            : dish.kind === 'egg'
              ? 'bg-amber-50 text-amber-700'
              : 'bg-rose-50 text-rose-700'
        }`}
      >
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            dish.kind === 'veg'
              ? 'bg-emerald-600'
              : dish.kind === 'egg'
                ? 'bg-amber-500'
                : 'bg-rose-700'
          }`}
        />
        {dish.kind === 'veg' ? 'Veg' : dish.kind === 'egg' ? 'Egg' : 'Non-veg'}
      </span>

      {/* Vegan compatible */}
      {dish.vegan_compatible === true && (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
          <Leaf size={compact ? 9 : 11} aria-hidden="true" />
          Vegan
        </span>
      )}

      {/* Allergen status */}
      {showAllergens && (
        allergensVerified ? (
          allergens.length > 0 ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2 py-0.5 font-medium text-muted">
              <ShieldCheck size={compact ? 9 : 11} className="text-success" aria-hidden="true" />
              {allergens.map(allergenLabel).join(', ')}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
              <ShieldCheck size={compact ? 9 : 11} aria-hidden="true" />
              No allergens
            </span>
          )
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 font-medium text-warning">
            <ShieldAlert size={compact ? 9 : 11} aria-hidden="true" />
            Unverified allergens
          </span>
        )
      )}
    </div>
  )
}

export function AllergenWarning({ dish }: { dish: DishBrief }) {
  const allergensVerified = dish.allergen_info === 'verified'
  const allergens = dish.allergens ?? []

  if (allergensVerified && allergens.length === 0) return null

  return (
    <div
      className={`flex items-start gap-1.5 rounded-lg px-2.5 py-1.5 text-xs ${
        allergensVerified
          ? 'bg-stone-50 text-muted'
          : 'bg-amber-50 font-medium text-warning'
      }`}
    >
      {allergensVerified ? (
        <>
          <ShieldCheck size={13} className="mt-0.5 shrink-0 text-success" aria-hidden="true" />
          <span>
            {allergens.length > 0
              ? `Contains: ${allergens.map(allergenLabel).join(', ')}`
              : 'No declared allergens'}
          </span>
        </>
      ) : (
        <>
          <ShieldAlert size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>Allergen data unverified. Treat as unknown.</span>
        </>
      )}
    </div>
  )
}