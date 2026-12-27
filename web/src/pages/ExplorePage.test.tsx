import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import { renderApp } from '../test/renderApp'
import type { SearchResponse } from '../types/api'

const EMPTY_RESULTS: SearchResponse = {
  results: [],
  hidden_for_safety: 0,
  hidden_unverified: 0,
  applied_profile: { diet: 'veg', allergens: ['peanut'] },
}

const RESULTS: SearchResponse = {
  results: [
    {
      restaurant_id: 'R002',
      name: 'Dosa Express 2',
      cuisines: ['South Indian'],
      rating: 4.2,
      is_open: true,
      distance_km: 1.8,
      eta_min: 22,
      description_clean: null,
      matching_dishes: [
        {
          dish_id: 'D0100',
          name: 'Masala Dosa',
          price_inr: 150,
          spice_level: 2,
          kind: 'veg',
          jain_friendly: true,
          prep_time_min: 10,
          allergen_info: 'verified',
          allergens: [],
          vegan_compatible: null,
          description_clean: null,
        },
      ],
    },
  ],
  hidden_for_safety: 1,
  hidden_unverified: 0,
  applied_profile: { diet: 'veg', allergens: ['peanut'] },
}

describe('ExplorePage', () => {
  it('sends URL filters to the backend with the exact query parameters', async () => {
    const { calls } = renderApp({
      route:
        '/explore?query=biryani&cuisine=Biryani&min_spice=3&max_price_inr=300&min_rating=4&max_eta_min=45&veg_only=true&include_closed=true',
      routes: [
        { method: 'GET', path: /^\/api\/restaurants\?/, handler: json(RESULTS) },
      ],
    })
    expect(await screen.findByText('Dosa Express 2')).toBeInTheDocument()
    const searchCall = calls.find((call) => call.pathname === '/api/restaurants')
    expect(searchCall).toBeDefined()
    const params = new URLSearchParams(searchCall!.search)
    expect(params.get('query')).toBe('biryani')
    expect(params.get('cuisine')).toBe('Biryani')
    expect(params.get('min_spice')).toBe('3')
    expect(params.get('max_price_inr')).toBe('300')
    expect(params.get('min_rating')).toBe('4')
    expect(params.get('max_eta_min')).toBe('45')
    expect(params.get('veg_only')).toBe('true')
    expect(params.get('include_closed')).toBe('true')
    expect(params.get('limit')).toBe('12')
    expect(params.get('offset')).toBe('0')
  })

  it('updates real filters and search text from the sidebar', async () => {
    const { calls, user } = renderApp({
      route: '/explore',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(RESULTS) }],
    })
    await screen.findByText('Dosa Express 2')

    await user.selectOptions(screen.getByLabelText('Cuisine'), 'Biryani')
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('cuisine')).toBe('Biryani')
    })

    await user.selectOptions(screen.getByLabelText('Spice level'), 'spicy')
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('min_spice')).toBe('3')
    })

    await user.type(screen.getByLabelText('Search menu or restaurant'), 'dosa')
    await user.click(screen.getByRole('button', { name: 'Apply search' }))
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('query')).toBe('dosa')
    })
  })

  it('shows an empty state and clears filters', async () => {
    const { calls, user } = renderApp({
      route: '/explore?cuisine=Seafood',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(EMPTY_RESULTS) }],
    })
    expect(await screen.findByText('No restaurants match these filters')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('cuisine')).toBeNull()
    })
  })

  it('offers to include closed restaurants when no open results are found', async () => {
    const { calls, user } = renderApp({
      route: '/explore',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(EMPTY_RESULTS) }],
    })
    expect(await screen.findByText('No restaurants match these filters')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Include closed restaurants' }))
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('include_closed')).toBe('true')
    })
  })

  it('shows the closed-hours message and next opening time when all restaurants are closed', async () => {
    const closedResults: SearchResponse = {
      ...EMPTY_RESULTS,
      availability: {
        city_restaurant_count: 3,
        matching_restaurant_count: 3,
        open_matching_count: 0,
        closed_matching_count: 3,
        all_matching_closed: true,
        next_opening_at: '2026-12-27T10:00:00+05:30',
      },
    }
    const { calls, user } = renderApp({
      route: '/explore',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(closedResults) }],
    })
    expect(
      await screen.findByText(
        'Restaurants are currently closed. Please check back during restaurant operating hours.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText(/Next opening:/)).toBeInTheDocument()
    expect(screen.getByText(/10:00/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Include closed restaurants' }))
    await waitFor(() => {
      const call = calls.filter((item) => item.pathname === '/api/restaurants').at(-1)
      expect(new URLSearchParams(call?.search).get('include_closed')).toBe('true')
    })
  })

  it('does not say restaurants are closed when the city has no restaurants', async () => {
    const noCityResults: SearchResponse = {
      ...EMPTY_RESULTS,
      availability: {
        city_restaurant_count: 0,
        matching_restaurant_count: 0,
        open_matching_count: 0,
        closed_matching_count: 0,
        all_matching_closed: false,
        next_opening_at: null,
      },
    }
    renderApp({
      route: '/explore',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(noCityResults) }],
    })
    expect(await screen.findByText('No restaurants in this city yet')).toBeInTheDocument()
    expect(
      screen.queryByText(
        'Restaurants are currently closed. Please check back during restaurant operating hours.',
      ),
    ).not.toBeInTheDocument()
  })

  it('shows a separate no-matching message when open restaurants exist', async () => {
    const noMatchResults: SearchResponse = {
      ...EMPTY_RESULTS,
      availability: {
        city_restaurant_count: 4,
        matching_restaurant_count: 0,
        open_matching_count: 0,
        closed_matching_count: 0,
        all_matching_closed: false,
        next_opening_at: null,
      },
    }
    renderApp({
      route: '/explore?cuisine=Seafood',
      routes: [{ method: 'GET', path: /^\/api\/restaurants\?/, handler: json(noMatchResults) }],
    })
    expect(await screen.findByText('No dishes match these filters')).toBeInTheDocument()
    expect(
      screen.queryByText(
        'Restaurants are currently closed. Please check back during restaurant operating hours.',
      ),
    ).not.toBeInTheDocument()
  })

  it('shows an API error and retries safely', async () => {
    let attempts = 0
    renderApp({
      route: '/explore',
      routes: [
        {
          method: 'GET',
          path: /^\/api\/restaurants\?/,
          handler: () => {
            attempts += 1
            if (attempts === 1) {
              return errorEnvelope('INTERNAL', 'Internal server error', 500)
            }
            return json(RESULTS)
          },
        },
      ],
    })
    expect(await screen.findByText('Internal server error')).toBeInTheDocument()
    screen.getByRole('button', { name: /Try again/i }).click()
    await waitFor(() => expect(screen.getByText('Dosa Express 2')).toBeInTheDocument())
    expect(attempts).toBe(2)
  })
})
