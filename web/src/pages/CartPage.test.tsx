import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import { FULL_CART, renderApp } from '../test/renderApp'
import type { Cart, Order, PreviewResponse } from '../types/api'

const DOSA_CART: Cart = FULL_CART

const HIGH_CART: Cart = {
  restaurant: { id: 'R001', name: 'Chaat Hub 1', is_open: true },
  items: [
    {
      dish_id: 'D0100',
      name: 'Party Platter',
      qty: 1,
      unit_price_inr: 2400,
      line_total_inr: 2400,
    },
  ],
  subtotal_inr: 2400,
  eta_min: 35,
  budget_inr: 500,
  over_budget: true,
  high_value: true,
  delivery_address: '12 Berry Lane',
}

function cartWithQty(qty: number): Cart {
  if (qty <= 0) {
    return {
      ...DOSA_CART,
      restaurant: null,
      items: [],
      subtotal_inr: 0,
      eta_min: 0,
    }
  }
  const subtotal = 120 * qty
  return {
    ...DOSA_CART,
    items: [
      {
        dish_id: 'D0001',
        name: 'Mysore Masala Dosa',
        qty,
        unit_price_inr: 120,
        line_total_inr: subtotal,
      },
    ],
    subtotal_inr: subtotal,
  }
}

function makePreview(overrides: Partial<PreviewResponse> = {}): PreviewResponse {
  return {
    confirmation_id: 'conf-1',
    expires_at: new Date(Date.now() + 5 * 60 * 1000).toISOString(),
    summary:
      'Restaurant: Chaat Hub 1\n2 x Mysore Masala Dosa — ₹120 each = ₹240\nTotal: ₹240\nDeliver to: 12 Berry Lane\nETA: 28 min',
    total_inr: 240,
    eta_min: 28,
    delivery_address: '12 Berry Lane',
    warnings: [],
    requires_high_value_ack: false,
    ...overrides,
  } as PreviewResponse
}

function makeOrder(overrides: Partial<Order> = {}): Order {
  return {
    id: 'order-1',
    restaurant_id: 'R001',
    restaurant_name: 'Chaat Hub 1',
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
    total_inr: 240,
    status: 'PLACED',
    eta_min: 28,
    eta_minutes_remaining: 28,
    delivery_address: '12 Berry Lane',
    placed_at: new Date().toISOString(),
    cancelled_at: null,
    history: [{ status: 'PLACED', at: new Date().toISOString() }],
    ...overrides,
  } as Order
}

describe('CartPage', () => {
  it('updates quantity and clears the cart through the real cart API', async () => {
    let serverCart: Cart = cartWithQty(2)
    const { calls, user } = renderApp({
      route: '/cart',
      cart: serverCart,
      routes: [
        { method: 'GET', path: '/api/cart', handler: () => json(serverCart) },
        {
          method: 'PATCH',
          path: '/api/cart/items/D0001',
          handler: (request) => {
            const body = request.body as { qty: number }
            serverCart = cartWithQty(body.qty)
            return json(serverCart)
          },
        },
        {
          method: 'DELETE',
          path: '/api/cart',
          handler: () => {
            serverCart = cartWithQty(0)
            return json(serverCart)
          },
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    const cartSection = screen.getByRole('region', { name: 'Cart items' })
    expect(await within(cartSection).findByText('Mysore Masala Dosa')).toBeInTheDocument()
    expect(screen.getByText('12 Berry Lane')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Increase Mysore Masala Dosa quantity' }))
    await waitFor(() => expect(screen.getByLabelText('Mysore Masala Dosa quantity')).toHaveTextContent('3'))
    expect(
      calls.find((call) => call.method === 'PATCH' && call.pathname === '/api/cart/items/D0001')?.body,
    ).toEqual({ qty: 3 })
    expect(within(cartSection).getAllByText('₹360').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByRole('button', { name: 'Open cart, 3 items' })).toBeInTheDocument()

    await user.click(within(cartSection).getByRole('button', { name: 'Clear' }))
    expect(await screen.findByRole('dialog', { name: 'Clear your cart?' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear cart' }))
    expect(await within(cartSection).findByText('Your cart is empty')).toBeInTheDocument()
    expect(calls.some((call) => call.method === 'DELETE' && call.pathname === '/api/cart')).toBe(true)
    expect(screen.getByRole('button', { name: 'Review order' })).toBeDisabled()
  })

  it('previews and places an ordinary order only after backend confirmation', async () => {
    let serverCart: Cart = DOSA_CART
    const placed = makeOrder()
    const { calls, user } = renderApp({
      route: '/cart',
      cart: DOSA_CART,
      routes: [
        { method: 'GET', path: '/api/cart', handler: () => json(serverCart) },
        {
          method: 'POST',
          path: '/api/orders/preview',
          handler: json(makePreview()),
        },
        {
          method: 'POST',
          path: '/api/orders',
          handler: (request) => {
            const body = request.body as { confirmation_id: string; acknowledge_high_value: boolean }
            if (body.confirmation_id !== 'conf-1') return errorEnvelope('CONFIRMATION_NOT_FOUND', 'Missing', 404)
            serverCart = cartWithQty(0)
            return json(placed)
          },
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    await user.click(screen.getByRole('button', { name: 'Review order' }))
    expect(await screen.findByText('Exact server summary')).toBeInTheDocument()
    expect(screen.getByText(/Restaurant: Chaat Hub 1/)).toBeInTheDocument()
    expect(screen.getByText(/2 x Mysore Masala Dosa/)).toBeInTheDocument()
    expect(screen.getByRole('timer')).toHaveTextContent(/Confirmation expires in [0-9]+:[0-9]{2}/)

    const placeButton = screen.getByRole('button', { name: 'Place order' })
    expect(placeButton).toBeEnabled()
    expect(screen.queryByRole('heading', { name: 'Order placed' })).not.toBeInTheDocument()

    await user.click(placeButton)
    expect(await screen.findByRole('heading', { name: 'Order placed' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Track order' })).toHaveAttribute('href', '/orders/order-1')
    const placeCall = calls.find((call) => call.method === 'POST' && call.pathname === '/api/orders')
    expect(placeCall?.body).toEqual({ confirmation_id: 'conf-1', acknowledge_high_value: false })
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Open cart, 0 items' })).toBeInTheDocument(),
    )
  })

  it('requires a separate high-value acknowledgement before placing the order', async () => {
    const placed = makeOrder({
      id: 'order-hv',
      total_inr: 2400,
      items: [{ dish_id: 'D0100', name: 'Party Platter', qty: 1, unit_price_inr: 2400, line_total_inr: 2400 }],
    })
    const { calls, user } = renderApp({
      route: '/cart',
      cart: HIGH_CART,
      routes: [
        { method: 'GET', path: '/api/cart', handler: json(HIGH_CART) },
        {
          method: 'POST',
          path: '/api/orders/preview',
          handler: json(
            makePreview({
              total_inr: 2400,
              summary: 'Restaurant: Chaat Hub 1\n1 x Party Platter — ₹2,400\nTotal: ₹2,400',
              requires_high_value_ack: true,
              warnings: ['High-value order: confirm the total of ₹2,400.'],
            }),
          ),
        },
        { method: 'POST', path: '/api/orders', handler: json(placed) },
      ],
    })

    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    expect(screen.getByText(/high-value order/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Review order' }))

    expect(await screen.findByText('High-value order: ₹2,400')).toBeInTheDocument()
    expect(screen.getByText('High-value order: confirm the total of ₹2,400.')).toBeInTheDocument()
    const checkbox = screen.getByRole('checkbox', { name: /I understand the total is ₹2,400/i })
    expect(checkbox).not.toBeChecked()
    const placeButton = screen.getByRole('button', { name: 'Place high-value order' })
    expect(placeButton).toBeDisabled()
    expect(calls.some((call) => call.pathname === '/api/orders')).toBe(false)

    await user.click(checkbox)
    expect(checkbox).toBeChecked()
    expect(placeButton).toBeEnabled()
    await user.click(placeButton)

    expect(await screen.findByRole('heading', { name: 'Order placed' })).toBeInTheDocument()
    const placeCall = calls.find((call) => call.method === 'POST' && call.pathname === '/api/orders')
    expect(placeCall?.body).toEqual({ confirmation_id: 'conf-1', acknowledge_high_value: true })
  })

  it('blocks an expired preview and offers no placement', async () => {
    const { user } = renderApp({
      route: '/cart',
      cart: DOSA_CART,
      routes: [
        {
          method: 'POST',
          path: '/api/orders/preview',
          handler: json(makePreview({ expires_at: new Date(Date.now() - 5000).toISOString() })),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    await user.click(screen.getByRole('button', { name: 'Review order' }))
    expect(await screen.findByText(/This preview expired/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Place order' })).toBeDisabled()
  })

  it('invalidates the preview when the cart changes', async () => {
    let serverCart: Cart = cartWithQty(2)
    const { user } = renderApp({
      route: '/cart',
      cart: DOSA_CART,
      routes: [
        { method: 'GET', path: '/api/cart', handler: () => json(serverCart) },
        {
          method: 'PATCH',
          path: '/api/cart/items/D0001',
          handler: (request) => {
            const body = request.body as { qty: number }
            serverCart = cartWithQty(body.qty)
            return json(serverCart)
          },
        },
        { method: 'POST', path: '/api/orders/preview', handler: json(makePreview()) },
      ],
    })

    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    await user.click(screen.getByRole('button', { name: 'Review order' }))
    await screen.findByText('Exact server summary')

    await user.click(screen.getByRole('button', { name: 'Increase Mysore Masala Dosa quantity' }))
    expect(await screen.findByText(/Your cart changed after this preview/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Place order' })).toBeDisabled()
  })

  it('shows a clear error when the backend rejects an empty-cart preview', async () => {
    const { user } = renderApp({
      route: '/cart',
      cart: DOSA_CART,
      routes: [
        {
          method: 'POST',
          path: '/api/orders/preview',
          handler: errorEnvelope('CART_EMPTY', 'Cart is empty', 409),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    await user.click(screen.getByRole('button', { name: 'Review order' }))
    expect(
      await screen.findByText('Your cart is empty. Add something before ordering.'),
    ).toBeInTheDocument()
  })

  it('reports a confirmation expiry returned when placing and disables retry with the stale preview', async () => {
    const { user } = renderApp({
      route: '/cart',
      cart: DOSA_CART,
      routes: [
        { method: 'POST', path: '/api/orders/preview', handler: json(makePreview()) },
        {
          method: 'POST',
          path: '/api/orders',
          handler: errorEnvelope('CONFIRMATION_EXPIRED', 'Confirmation expired', 409),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Your order, checked twice' })
    await user.click(screen.getByRole('button', { name: 'Review order' }))
    await screen.findByText('Exact server summary')
    await user.click(screen.getByRole('button', { name: 'Place order' }))
    expect(
      await screen.findByText('This order preview expired. Create a new preview to continue.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Place order' })).toBeDisabled()
    expect(screen.queryByRole('heading', { name: 'Order placed' })).not.toBeInTheDocument()
  })
})

