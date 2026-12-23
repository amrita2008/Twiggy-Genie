import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { EMPTY_CART, FULL_CART, renderApp } from '../test/renderApp'
import { json, type MockRoute } from '../test/mockApi'
import type { Cart } from '../types/api'

function cartWith(
  dishId: string,
  name: string,
  unitPrice: number,
  qty: number,
  restaurant = { id: 'R001', name: 'Chaat Hub 1', is_open: true },
): Cart {
  if (qty <= 0) return EMPTY_CART
  return {
    restaurant,
    items: [
      {
        dish_id: dishId,
        name,
        qty,
        unit_price_inr: unitPrice,
        line_total_inr: unitPrice * qty,
      },
    ],
    subtotal_inr: unitPrice * qty,
    eta_min: 24,
    budget_inr: 500,
    over_budget: false,
    high_value: false,
    delivery_address: '12 Berry Lane',
  }
}

const MENU_R001 = {
  restaurant: {
    restaurant_id: 'R001',
    name: 'Chaat Hub 1',
    cuisines: ['South Indian', 'Street Food'],
    rating: 4.7,
    is_open: true,
    distance_km: 2.4,
    eta_min: 24,
    description_clean: 'South Indian favourites in Bengaluru.',
  },
  dishes: [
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
      description_clean: 'Crisp dosa with a fiery red chutney.',
    },
    {
      dish_id: 'D0002',
      name: 'Paneer Tikka',
      price_inr: 90,
      spice_level: 1,
      kind: 'veg',
      jain_friendly: true,
      prep_time_min: 10,
      allergen_info: 'unverified',
      allergens: null,
      vegan_compatible: true,
      description_clean: null,
    },
  ],
  hidden_for_safety: 2,
  hidden_unverified: 1,
}

const MENU_R002 = {
  restaurant: {
    restaurant_id: 'R002',
    name: 'Dosa Express 2',
    cuisines: ['South Indian'],
    rating: 4.2,
    is_open: true,
    distance_km: 1.8,
    eta_min: 22,
    description_clean: null,
  },
  dishes: [
    {
      dish_id: 'D0200',
      name: 'Mysore Masala Dosa',
      price_inr: 150,
      spice_level: 2,
      kind: 'veg',
      jain_friendly: false,
      prep_time_min: 10,
      allergen_info: 'verified',
      allergens: [],
      vegan_compatible: null,
      description_clean: null,
    },
  ],
  hidden_for_safety: 0,
  hidden_unverified: 0,
}

describe('RestaurantPage', () => {
  it('renders the backend safe menu with verified and unverified dietary details', async () => {
    renderApp({
      route: '/restaurant/R001',
      routes: [
        { method: 'GET', path: '/api/restaurants/R001/menu', handler: json(MENU_R001) },
      ],
    })

    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
    expect(screen.getByText('Open now')).toBeInTheDocument()
    expect(screen.getByText(/24 min estimated/)).toBeInTheDocument()
    expect(screen.getByText(/2 dishes are hidden/)).toBeInTheDocument()
    expect(screen.getByText(/1 dish has unverified allergen data/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Mysore Masala Dosa' })).toBeInTheDocument()
    expect(screen.getAllByText('₹120').length).toBeGreaterThan(0)
    expect(screen.getByText('Contains: Dairy')).toBeInTheDocument()
    expect(screen.getByText('Spice 3/5')).toBeInTheDocument()
    expect(screen.getByText('Vegan status unknown')).toBeInTheDocument()
    expect(screen.getByText('Allergen data unverified. Treat as unknown.')).toBeInTheDocument()
    expect(screen.getByText('Vegan compatible')).toBeInTheDocument()
    expect(screen.getByText('Jain friendly')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Add Mysore Masala Dosa to cart' }),
    ).toBeInTheDocument()

    expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('narrows the safe menu locally without calling the backend again', async () => {
    const { calls, user } = renderApp({
      route: '/restaurant/R001',
      routes: [
        { method: 'GET', path: '/api/restaurants/R001/menu', handler: json(MENU_R001) },
      ],
    })
    await screen.findByRole('heading', { name: 'Chaat Hub 1' })
    const menuCallsBefore = calls.filter((call) => call.pathname === '/api/restaurants/R001/menu').length

    await user.type(screen.getByLabelText('Search this menu'), 'paneer')
    expect(screen.queryByRole('heading', { name: 'Mysore Masala Dosa' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Paneer Tikka' })).toBeInTheDocument()

    await user.clear(screen.getByLabelText('Search this menu'))
    await user.click(screen.getByRole('button', { name: 'Egg' }))
    expect(screen.getByText('No dishes match')).toBeInTheDocument()
    const menuCallsAfter = calls.filter((call) => call.pathname === '/api/restaurants/R001/menu').length
    expect(menuCallsAfter).toBe(menuCallsBefore)
  })

  it('adds to cart and keeps quantity and removal in sync with the server cart', async () => {
    let serverCart: Cart = EMPTY_CART
    const cartRoutes: MockRoute[] = [
      { method: 'GET', path: '/api/cart', handler: () => json(serverCart) },
      {
        method: 'POST',
        path: '/api/cart/items',
        handler: (request) => {
          const body = request.body as { dish_id: string; qty: number }
          serverCart = cartWith(body.dish_id, 'Mysore Masala Dosa', 120, body.qty)
          return json(serverCart)
        },
      },
      {
        method: 'PATCH',
        path: '/api/cart/items/D0001',
        handler: (request) => {
          const body = request.body as { qty: number }
          serverCart = cartWith('D0001', 'Mysore Masala Dosa', 120, body.qty)
          return json(serverCart)
        },
      },
      {
        method: 'DELETE',
        path: '/api/cart/items/D0001',
        handler: () => {
          serverCart = EMPTY_CART
          return json(serverCart)
        },
      },
    ]
    const { calls, user } = renderApp({
      route: '/restaurant/R001',
      cart: EMPTY_CART,
      routes: [
        ...cartRoutes,
        { method: 'GET', path: '/api/restaurants/R001/menu', handler: json(MENU_R001) },
      ],
    })

    await screen.findByRole('heading', { name: 'Chaat Hub 1' })
    await user.click(screen.getByRole('button', { name: 'Add Mysore Masala Dosa to cart' }))

    const qtyLabel = await screen.findByLabelText('Mysore Masala Dosa quantity')
    expect(qtyLabel).toHaveTextContent('1')
    const addCall = calls.find(
      (call) => call.method === 'POST' && call.pathname === '/api/cart/items',
    )
    expect(addCall?.body).toEqual({ dish_id: 'D0001', qty: 1, mode: 'add', replace_cart: false })

    await user.click(screen.getByRole('button', { name: 'Increase Mysore Masala Dosa quantity' }))
    await waitFor(() => expect(screen.getByLabelText('Mysore Masala Dosa quantity')).toHaveTextContent('2'))
    expect(
      calls.filter((call) => call.method === 'PATCH' && call.pathname === '/api/cart/items/D0001').at(-1)?.body,
    ).toEqual({ qty: 2 })

    await user.click(screen.getByRole('button', { name: 'Decrease Mysore Masala Dosa quantity' }))
    await waitFor(() => expect(screen.getByLabelText('Mysore Masala Dosa quantity')).toHaveTextContent('1'))
    expect(
      calls.filter((call) => call.method === 'PATCH' && call.pathname === '/api/cart/items/D0001').at(-1)?.body,
    ).toEqual({ qty: 1 })

    await user.click(screen.getByRole('button', { name: 'Remove Mysore Masala Dosa' }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Add Mysore Masala Dosa to cart' })).toBeInTheDocument(),
    )
    expect(calls.some((call) => call.method === 'DELETE' && call.pathname === '/api/cart/items/D0001')).toBe(true)
  })

  it('explains a restaurant mismatch and only replaces the cart after explicit confirmation', async () => {
    let serverCart: Cart = FULL_CART
    const { calls, user } = renderApp({
      route: '/restaurant/R002',
      cart: FULL_CART,
      routes: [
        { method: 'GET', path: '/api/cart', handler: () => json(serverCart) },
        {
          method: 'GET',
          path: '/api/restaurants/R002/menu',
          handler: json(MENU_R002),
        },
        {
          method: 'POST',
          path: '/api/cart/items',
          handler: (request) => {
            const body = request.body as { replace_cart: boolean }
            if (!body.replace_cart) {
              return {
                status: 409,
                body: {
                  error: {
                    code: 'CART_RESTAURANT_MISMATCH',
                    message: 'Cart belongs to another restaurant',
                    details: {},
                  },
                },
              }
            }
            serverCart = cartWith('D0200', 'Mysore Masala Dosa', 150, 1, {
              id: 'R002',
              name: 'Dosa Express 2',
              is_open: true,
            })
            return json(serverCart)
          },
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Dosa Express 2' })
    await user.click(screen.getByRole('button', { name: 'Add Mysore Masala Dosa to cart' }))
    expect(await screen.findByRole('dialog', { name: 'Start a new cart?' })).toBeInTheDocument()
    expect(screen.getByText(/Chaat Hub 1/)).toBeInTheDocument()
    expect(calls.filter((call) => call.method === 'POST').length).toBe(1)

    await user.click(screen.getByRole('button', { name: 'Replace cart' }))
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Start a new cart?' })).not.toBeInTheDocument(),
    )
    const postCalls = calls.filter((call) => call.method === 'POST' && call.pathname === '/api/cart/items')
    expect(postCalls.length).toBe(2)
    expect(postCalls[1].body).toEqual({
      dish_id: 'D0200',
      qty: 1,
      mode: 'add',
      replace_cart: true,
    })
  })

  it('shows a menu API failure and retries', async () => {
    let attempts = 0
    const { user } = renderApp({
      route: '/restaurant/R001',
      routes: [
        {
          method: 'GET',
          path: '/api/restaurants/R001/menu',
          handler: () => {
            attempts += 1
            if (attempts === 1) {
              return { status: 500, body: { error: { code: 'INTERNAL', message: 'Menu unavailable right now' } } }
            }
            return json(MENU_R001)
          },
        },
      ],
    })
    expect(await screen.findByText('Menu unavailable right now')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Try again/i }))
    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
  })
})
