import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthProvider } from '../context/AuthContext'
import { CartProvider } from '../context/CartContext'
import type { Cart, Profile } from '../types/api'
import { createFetchMock, errorEnvelope, json, type MockRoute } from './mockApi'

export const TEST_USER = {
  user_id: '11111111-1111-1111-1111-111111111111',
  email: 'tester@example.com',
}

export const TEST_PROFILE: Profile = {
  user_id: TEST_USER.user_id,
  address: '12 Berry Lane',
  city: 'Bengaluru',
  lat: null,
  lng: null,
  diet: 'veg',
  allergens: ['peanut'],
  default_budget_inr: 500,
}

export const EMPTY_CART: Cart = {
  restaurant: null,
  items: [],
  subtotal_inr: 0,
  eta_min: 0,
  budget_inr: 500,
  over_budget: false,
  high_value: false,
  delivery_address: '12 Berry Lane',
}

export const FULL_CART: Cart = {
  restaurant: { id: 'R001', name: 'Chaat Hub 1', is_open: true },
  items: [
    {
      dish_id: 'D0001',
      name: 'Mysore Masala Dosa',
      qty: 2,
      unit_price_inr: 120,
      line_total_inr: 240,
    },
  ],
  subtotal_inr: 240,
  eta_min: 28,
  budget_inr: 500,
  over_budget: false,
  high_value: false,
  delivery_address: '12 Berry Lane',
}

export interface RenderAppOptions {
  route?: string
  authenticated?: boolean
  profile?: Profile
  cart?: Cart
  routes?: MockRoute[]
  orders?: unknown[]
}

export function renderApp(options: RenderAppOptions = {}) {
  const {
    route = '/',
    authenticated = true,
    profile = TEST_PROFILE,
    cart = EMPTY_CART,
    routes = [],
    orders = [],
  } = options

  const baseRoutes: MockRoute[] = authenticated
    ? [
        { method: 'GET', path: '/api/auth/me', handler: json(TEST_USER) },
        { method: 'GET', path: '/api/profile', handler: json(profile) },
        { method: 'POST', path: '/api/auth/logout', handler: json({ status: 'ok' }) },
        { method: 'GET', path: '/api/cart', handler: json(cart) },
        { method: 'GET', path: '/api/orders', handler: json(orders) },
        { method: 'GET', path: '/api/agent/conversations', handler: json([]) },
      ]
    : [
        {
          method: 'GET',
          path: '/api/auth/me',
          handler: errorEnvelope('UNAUTHENTICATED', 'Authentication required', 401),
        },
      ]

  const { fetchMock, calls } = createFetchMock([...routes, ...baseRoutes])
  vi.stubGlobal('fetch', fetchMock)
  const result = render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <CartProvider>
          <AppRoutes />
        </CartProvider>
      </AuthProvider>
    </MemoryRouter>,
  )
  return { result, fetchMock, calls, user: userEvent.setup() }
}
