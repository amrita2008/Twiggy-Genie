import { describe, expect, it } from 'vitest'
import { render } from '@testing-library/react'
import { DietaryBadge, AllergenWarning } from './DietaryBadge'
import type { DishBrief } from '../types/api'

const vegDish: DishBrief = {
  dish_id: 'D0100',
  name: 'Masala Dosa',
  price_inr: 120,
  kind: 'veg',
  allergen_info: 'verified',
  allergens: [],
  vegan_compatible: true,
  jain_friendly: false,
  spice_level: 2,
  prep_time_min: 10,
  description_clean: 'A classic South Indian crisp crepe.',
}

const eggDish: DishBrief = {
  dish_id: 'D0200',
  name: 'Egg Fried Rice',
  price_inr: 180,
  kind: 'egg',
  allergen_info: 'verified',
  allergens: ['egg'],
  vegan_compatible: false,
  jain_friendly: false,
  spice_level: 1,
  prep_time_min: 5,
  description_clean: 'Rice stir-fried with egg.',
}

const nonVegDish: DishBrief = {
  dish_id: 'D0300',
  name: 'Chicken Curry',
  price_inr: 280,
  kind: 'non-veg',
  allergen_info: 'verified',
  allergens: ['peanut'],
  vegan_compatible: false,
  jain_friendly: false,
  spice_level: 3,
  prep_time_min: 20,
  description_clean: 'Spicy chicken curry with coconut milk.',
}

const unverifiedDish: DishBrief = {
  dish_id: 'D0400',
  name: 'Special Thali',
  price_inr: 350,
  kind: 'non-veg',
  allergen_info: 'unverified',
  allergens: [],
  vegan_compatible: null,
  jain_friendly: false,
  spice_level: 4,
  prep_time_min: 15,
  description_clean: 'Chef special today.',
}

describe('DietaryBadge', () => {
  it('shows vegetarian kind badge for veg dishes', () => {
    const { container } = render(<DietaryBadge dish={vegDish} />)
    expect(container.textContent).toContain('Veg')
  })

  it('shows egg kind badge for egg dishes', () => {
    const { container } = render(<DietaryBadge dish={eggDish} />)
    expect(container.textContent).toContain('Egg')
  })

  it('shows non-vegetarian kind badge for non-veg dishes', () => {
    const { container } = render(<DietaryBadge dish={nonVegDish} />)
    expect(container.textContent).toContain('Non-veg')
  })

  it('shows vegan compatible badge when vegan_compatible is true', () => {
    const { container } = render(<DietaryBadge dish={vegDish} />)
    expect(container.textContent).toContain('Vegan')
  })

  it('shows no allergens when allergen_info is verified and no allergens', () => {
    const { container } = render(<DietaryBadge dish={vegDish} />)
    expect(container.textContent).toContain('No allergens')
  })

  it('shows unverified allergen badge when allergen_info is unverified', () => {
    const { container } = render(<DietaryBadge dish={unverifiedDish} showAllergens={true} />)
    expect(container.textContent).toContain('Unverified allergens')
  })

  it('renders in compact mode', () => {
    const { container } = render(<DietaryBadge dish={vegDish} compact />)
    expect(container.querySelector('[class*="text-[10px]"]')).toBeInTheDocument()
  })
})

describe('AllergenWarning', () => {
  it('shows unverified allergen warning when allergen_info is unverified', () => {
    const { container } = render(<AllergenWarning dish={unverifiedDish} />)
    expect(container.textContent).toContain('Allergen data unverified')
  })

  it('returns null when allergen_info verified and no allergens', () => {
    const { container } = render(<AllergenWarning dish={vegDish} />)
    expect(container.textContent).toBe('')
  })

  it('shows contains allergens when verified with allergens', () => {
    const { container } = render(<AllergenWarning dish={nonVegDish} />)
    expect(container.textContent?.toLowerCase()).toContain('contains: peanut')
  })
})
