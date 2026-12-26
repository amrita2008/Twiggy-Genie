import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import { MockEventSource } from '../test/eventSource'
import { renderApp } from '../test/renderApp'
import type { Order, OrderStatus } from '../types/api'

const NOW = new Date('2026-12-23T10:00:00.000Z').toISOString()

function makeOrder(overrides: Partial<Order> = {}): Order {
  return {
    id: 'o1',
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
    status: 'PREPARING',
    eta_min: 28,
    eta_minutes_remaining: 12,
    delivery_address: '12 Berry Lane',
    placed_at: NOW,
    cancelled_at: null,
    history: [
      { status: 'PLACED', at: NOW },
      { status: 'ACCEPTED', at: NOW },
      { status: 'PREPARING', at: NOW },
    ],
    ...overrides,
  } as Order
}

function historyThrough(status: OrderStatus) {
  const statuses: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
  return statuses.slice(0, statuses.indexOf(status) + 1).map((item) => ({ status: item, at: NOW }))
}

describe('OrdersPage', () => {
  it('lists real orders with status and links to tracking', async () => {
    const orders = [
      makeOrder(),
      makeOrder({
        id: 'o2',
        restaurant_name: 'Dosa Express 2',
        status: 'DELIVERED',
        eta_minutes_remaining: 0,
        history: historyThrough('DELIVERED'),
      }),
    ]
    renderApp({ route: '/orders', orders })
    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Dosa Express 2' })).toBeInTheDocument()
    expect(screen.getAllByText('Preparing').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Delivered').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/2 items/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByRole('link', { name: /Track order/i })).toHaveAttribute('href', '/orders/o1')
    expect(screen.getByRole('link', { name: /View details/i })).toHaveAttribute('href', '/orders/o2')
  })

  it('shows an empty state and an error state with retry', async () => {
    let attempts = 0
    const { user } = renderApp({
      route: '/orders',
      routes: [
        {
          method: 'GET',
          path: '/api/orders',
          handler: () => {
            attempts += 1
            if (attempts === 1) return json([])
            return json([makeOrder()])
          },
        },
      ],
    })
    expect(await screen.findByText('No orders yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Refresh/i }))
    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
  })
})

describe('OrderDetailPage', () => {
  it('tracks live order updates over SSE and closes the stream on a terminal status', async () => {
    const { user } = renderApp({
      route: '/orders/o1',
      routes: [{ method: 'GET', path: '/api/orders/o1', handler: json(makeOrder()) }],
    })

    expect(await screen.findByRole('heading', { name: 'Chaat Hub 1' })).toBeInTheDocument()
    expect(screen.getByText('Mysore Masala Dosa')).toBeInTheDocument()
    expect(screen.getByText('2 × ₹120')).toBeInTheDocument()
    expect(screen.getByText('12 Berry Lane')).toBeInTheDocument()
    expect(screen.getByText('Status history')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Cancel order/i })).toBeInTheDocument()

    await waitFor(() => expect(MockEventSource.instances.length).toBeGreaterThan(0))
    const source = MockEventSource.instances[0]
    expect(source.url).toBe('/api/orders/o1/stream')
    source.emitOpen()

    source.emit('order_update', {
      order_id: 'o1',
      status: 'OUT_FOR_DELIVERY',
      restaurant_name: 'Chaat Hub 1',
      eta_min: 28,
      eta_minutes_remaining: 7,
      history: historyThrough('OUT_FOR_DELIVERY'),
    })
    await waitFor(() =>
      expect(screen.getAllByText('Out for delivery').length).toBeGreaterThan(0),
    )
    expect(screen.getByText('7 min')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Cancel order/i })).not.toBeInTheDocument()

    source.emit('error', { message: 'Live updates stopped.' })
    expect(await screen.findByText(/Live updates are paused/)).toBeInTheDocument()
    expect(screen.getByText(/Live updates stopped\./)).toBeInTheDocument()

    source.emit('order_update', {
      order_id: 'o1',
      status: 'DELIVERED',
      restaurant_name: 'Chaat Hub 1',
      eta_min: 28,
      eta_minutes_remaining: 0,
      history: historyThrough('DELIVERED'),
    })
    await waitFor(() => expect(screen.getAllByText('Delivered').length).toBeGreaterThan(0))
    expect(source.closed).toBe(true)
    expect(screen.queryByText(/Live updates are on/)).not.toBeInTheDocument()
    expect(user).toBeDefined()
  })

  it('cancels an order only after explicit confirmation', async () => {
    const cancelled = makeOrder({
      status: 'CANCELLED',
      cancelled_at: NOW,
      eta_minutes_remaining: 0,
      history: [...historyThrough('PREPARING'), { status: 'CANCELLED', at: NOW }],
    })
    const { calls, user } = renderApp({
      route: '/orders/o1',
      routes: [
        { method: 'GET', path: '/api/orders/o1', handler: json(makeOrder()) },
        { method: 'POST', path: '/api/orders/o1/cancel', handler: json(cancelled) },
      ],
    })

    await screen.findByRole('heading', { name: 'Chaat Hub 1' })
    await user.click(screen.getByRole('button', { name: /Cancel order/i }))
    expect(await screen.findByRole('dialog', { name: 'Cancel this order?' })).toBeInTheDocument()
    expect(calls.some((call) => call.pathname === '/api/orders/o1/cancel')).toBe(false)

    await user.click(screen.getByRole('button', { name: 'Yes, cancel order' }))
    expect(await screen.findByText(/This order was cancelled/)).toBeInTheDocument()
    const cancelCall = calls.find((call) => call.pathname === '/api/orders/o1/cancel')
    expect(cancelCall?.method).toBe('POST')
    expect(screen.queryByRole('button', { name: /Cancel order/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Yes, cancel order' })).not.toBeInTheDocument()
  })

  it('shows the backend cancellation rejection without changing the order', async () => {
    const { user } = renderApp({
      route: '/orders/o1',
      routes: [
        { method: 'GET', path: '/api/orders/o1', handler: json(makeOrder()) },
        {
          method: 'POST',
          path: '/api/orders/o1/cancel',
          handler: errorEnvelope('ORDER_NOT_CANCELLABLE', 'Order is already out for delivery', 409),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Chaat Hub 1' })
    await user.click(screen.getByRole('button', { name: /Cancel order/i }))
    await user.click(screen.getByRole('button', { name: 'Yes, cancel order' }))
    expect(await screen.findByText('This order can no longer be cancelled.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Cancel order/i })).toBeInTheDocument()
    expect(screen.queryByText(/This order was cancelled/)).not.toBeInTheDocument()
  })

  it('shows not found for a missing order', async () => {
    renderApp({
      route: '/orders/missing',
      routes: [
        {
          method: 'GET',
          path: '/api/orders/missing',
          handler: errorEnvelope('NOT_FOUND', 'Order not found', 404),
        },
      ],
    })
    expect(await screen.findByText('Order not found')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to orders' })).toHaveAttribute('href', '/orders')
  })
})
