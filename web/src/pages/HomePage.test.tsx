import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { json } from '../test/mockApi'
import { renderApp } from '../test/renderApp'
import type { SearchResponse } from '../types/api'

const SEARCH_RESPONSE: SearchResponse = {
  results: [
    {
      restaurant_id: 'R001',
      name: 'Chaat Hub 1',
      cuisines: ['South Indian', 'Street Food'],
      rating: 4.7,
      is_open: true,
      distance_km: 2.4,
      eta_min: 24,
      description_clean: 'South Indian favourites in Bengaluru.',
      matching_dishes: [
        {
          dish_id: 'D0001',
          name: 'Mysore Masala Dosa',
          price_inr: 120,
          spice_level: 3,
          kind: 'veg',
          jain_friendly: false,
          prep_time_min: 12,
          allergen_info: 'verified',
          allergens: ['dairy'],
          vegan_compatible: null,
          description_clean: null,
        },
      ],
    },
  ],
  hidden_for_safety: 2,
  hidden_unverified: 1,
  applied_profile: { diet: 'veg', allergens: ['peanut'] },
}

describe('HomePage', () => {
  it('shows the hero, offers, categories and sign-in prompt for guests', async () => {
    renderApp({ route: '/', authenticated: false })
    expect(await screen.findByRole('heading', { name: /Good food\./i })).toBeInTheDocument()
    expect(screen.getByText('Find something delicious for today.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Explore food/i })).toHaveAttribute('href', '/explore')

    const spicyLinks = screen.getAllByRole('link', { name: /Something spicy/i })
    expect(spicyLinks.length).toBeGreaterThan(0)
    expect(spicyLinks.every((link) => link.getAttribute('href') === '/explore?min_spice=3')).toBe(true)

    expect(screen.getByRole('link', { name: /Biryani/i })).toHaveAttribute(
      'href',
      '/explore?cuisine=Biryani',
    )
    expect(screen.getByText('Sign in to see real menus near you')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Log in/i }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('search').length).toBeGreaterThan(0)
  })

  it('loads real restaurant results and profile context for signed-in users', async () => {
    const { calls } = renderApp({
      route: '/',
      routes: [
        {
          method: 'GET',
          path: /^\/api\/restaurants\?limit=12$/,
          handler: json(SEARCH_RESPONSE),
        },
      ],
    })

    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
    expect(screen.getByText('4.7')).toBeInTheDocument()
    expect(screen.getByText('24 min')).toBeInTheDocument()
    expect(screen.getByText('Open now')).toBeInTheDocument()
    expect(screen.getByText(/2 dishes are hidden for your diet and allergens/i)).toBeInTheDocument()
    expect(screen.getAllByText('Mysore Masala Dosa').length).toBeGreaterThan(0)
    expect(screen.getByText('Profile applied:')).toBeInTheDocument()
    expect(screen.getByText('Vegetarian')).toBeInTheDocument()
    expect(screen.getByText('Allergens: Peanut')).toBeInTheDocument()
    expect(calls.some((call) => call.pathname === '/api/restaurants')).toBe(true)
  })

  it('shows an error state and retries the search', async () => {
    let attempts = 0
    const { user } = renderApp({
      route: '/',
      routes: [
        {
          method: 'GET',
          path: /^\/api\/restaurants\?limit=12$/,
          handler: () => {
            attempts += 1
            if (attempts === 1) {
              return {
                status: 503,
                body: { error: { code: 'NOT_READY', message: 'Service unavailable' } },
              }
            }
            return json(SEARCH_RESPONSE)
          },
        },
      ],
    })
    expect(await screen.findByText('Service unavailable')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Try again/i }))
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument())
    expect(attempts).toBe(2)
  })
})
