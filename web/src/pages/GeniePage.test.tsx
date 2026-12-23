import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { errorEnvelope, json, sse, type MockRoute } from '../test/mockApi'
import { FULL_CART, renderApp } from '../test/renderApp'
import type { Cart, Order } from '../types/api'

const STREAM_PATH = /^\/api\/agent\/conversations\/[^/]+\/stream$/
const FUTURE = () => new Date(Date.now() + 5 * 60 * 1000).toISOString()

const HV_CART: Cart = {
  restaurant: { id: 'R001', name: 'Chaat Hub 1', is_open: true },
  items: [
    { dish_id: 'D0100', name: 'Party Platter', qty: 1, unit_price_inr: 2400, line_total_inr: 2400 },
  ],
  subtotal_inr: 2400,
  eta_min: 35,
  budget_inr: 500,
  over_budget: true,
  high_value: true,
  delivery_address: '12 Berry Lane',
}

function approvalData(overrides: Record<string, unknown> = {}) {
  return {
    confirmation_id: 'conf-1',
    expires_at: FUTURE(),
    summary:
      'Restaurant: Chaat Hub 1\n2 x Mysore Masala Dosa — ₹120 each = ₹240\nTotal: ₹240\nDeliver to: 12 Berry Lane\nETA: 28 min',
    total_inr: 240,
    eta_min: 28,
    delivery_address: '12 Berry Lane',
    requires_high_value_ack: false,
    warnings: [],
    ...overrides,
  }
}

function placedOrder(overrides: Partial<Order> = {}): Order {
  return {
    id: 'order-99',
    restaurant_id: 'R001',
    restaurant_name: 'Chaat Hub 1',
    items: [
      { dish_id: 'D0001', name: 'Mysore Masala Dosa', qty: 2, unit_price_inr: 120, line_total_inr: 240 },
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

function createRoutes(id: string, streamHandler: (body: Record<string, unknown>) => ReturnType<typeof sse>): MockRoute[] {
  return [
    { method: 'POST', path: '/api/agent/conversations', handler: json({ conversation_id: id, created_at: new Date().toISOString() }) },
    {
      method: 'POST',
      path: STREAM_PATH,
      handler: (request) => streamHandler(request.body as Record<string, unknown>),
    },
  ]
}

async function sendChat(
  user: ReturnType<typeof renderApp>['user'],
  text: string,
  conversation?: HTMLElement,
) {
  const scope = conversation ?? screen.getByRole('region', { name: 'Genie conversation' })
  await user.type(within(scope).getByLabelText('Message Genie'), text)
  await user.click(within(scope).getByRole('button', { name: 'Send message' }))
}

describe('GeniePage', () => {
  it('loads conversation history and ignores tool-only history rows', async () => {
    const { user } = renderApp({
      route: '/genie',
      routes: [
        {
          method: 'GET',
          path: '/api/agent/conversations',
          handler: json([{ conversation_id: 'c1' }]),
        },
        {
          method: 'GET',
          path: '/api/agent/conversations/c1/history',
          handler: json({
            conversation_id: 'c1',
            messages: [
              { role: 'user', content: { text: 'Find dosa' }, created_at: new Date().toISOString() },
              { role: 'tool', content: { tool: 'search_restaurants', result: { secret: true } }, created_at: new Date().toISOString() },
              { role: 'assistant', content: { text: 'Here are options.' }, created_at: new Date().toISOString() },
            ],
          }),
        },
        {
          method: 'POST',
          path: '/api/agent/conversations',
          handler: json({ conversation_id: 'c-new', created_at: new Date().toISOString() }),
        },
      ],
    })

    expect(await screen.findByText('Here are options.')).toBeInTheDocument()
    expect(screen.getByText('Find dosa')).toBeInTheDocument()
    expect(screen.queryByText(/search_restaurants/)).not.toBeInTheDocument()
    expect(screen.queryByText(/secret/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('Conversation history')).toHaveValue('c1')
    expect(screen.getByRole('option', { name: 'Chat 1' })).toBeInTheDocument()
    expect(screen.getByLabelText('Message Genie')).toBeEnabled()

    await user.click(screen.getByRole('button', { name: /New chat/i }))
    expect(await screen.findByRole('heading', { name: 'What are you in the mood for?' })).toBeInTheDocument()
    expect(screen.queryByText('Here are options.')).not.toBeInTheDocument()
    expect(screen.queryByText('Find dosa')).not.toBeInTheDocument()
  })

  it('streams SSE, deduplicates repeated event ids, shows approval and only confirms after the place_order result', async () => {
    let orderPlaced = false
    const order = placedOrder()
    const routes: MockRoute[] = [
      ...createRoutes('c2', (body) => {
        if (body.message === 'Yes, I approve this order.') {
          orderPlaced = true
          return sse([
            { event: 'message_start', event_id: 'p-ms', data: { conversation_id: 'c2' } },
            { event: 'tool_call', event_id: 'p-tc', data: { tool: 'place_order', arguments: {} } },
            {
              event: 'tool_result',
              event_id: 'p-tr',
              data: { tool: 'place_order', ok: true, result: order },
            },
            {
              event: 'message_complete',
              event_id: 'p-mc',
              data: { text: 'Your order is placed.', conversation_id: 'c2' },
            },
          ])
        }
        return sse([
          { event: 'message_start', event_id: 'ms', data: { conversation_id: 'c2' } },
          { event: 'assistant_delta', event_id: 'd1', data: { text: 'Let me look. ' } },
          { event: 'assistant_delta', event_id: 'd1', data: { text: 'DUPLICATE SHOULD NOT APPEAR' } },
          { event: 'tool_call', event_id: 'tc1', data: { tool: 'search_restaurants', arguments: { query: 'spicy' } } },
          {
            event: 'tool_result',
            event_id: 'tr1',
            data: { tool: 'search_restaurants', ok: true, result: { results: [{ restaurant_id: 'R001' }] } },
          },
          { event: 'tool_call', event_id: 'tc2', data: { tool: 'preview_order', arguments: {} } },
          {
            event: 'tool_result',
            event_id: 'tr2',
            data: { tool: 'preview_order', ok: true, result: { total_inr: 240, requires_high_value_ack: false } },
          },
          { event: 'approval_required', event_id: 'ar1', data: approvalData() },
          {
            event: 'message_complete',
            event_id: 'mc1',
            data: { text: 'Shall I place this order?', conversation_id: 'c2', requires_approval: true },
          },
        ])
      }),
      {
        method: 'GET',
        path: '/api/orders',
        handler: () => json(orderPlaced ? [order] : []),
      },
    ]
    const { calls, user } = renderApp({ route: '/genie', cart: FULL_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })

    await sendChat(user, 'Find me something spicy', conversation)
    expect(await within(conversation).findByText('Shall I place this order?')).toBeInTheDocument()
    expect(within(conversation).queryByText(/DUPLICATE/)).not.toBeInTheDocument()
    expect(within(conversation).getByText('Searching restaurants')).toBeInTheDocument()
    expect(within(conversation).getByText('1 restaurant found')).toBeInTheDocument()
    expect(within(conversation).getByText('Preparing your order summary')).toBeInTheDocument()
    expect(within(conversation).getByText('Summary ready · ₹240')).toBeInTheDocument()
    expect(within(conversation).getByRole('heading', { name: 'Review your order' })).toBeInTheDocument()
    expect(within(conversation).getByText('Exact preview from the server')).toBeInTheDocument()
    expect(within(conversation).getByText(/2 x Mysore Masala Dosa/)).toBeInTheDocument()
    expect(within(conversation).getAllByText('₹240').length).toBeGreaterThanOrEqual(1)
    expect(within(conversation).queryByRole('heading', { name: 'Order placed' })).not.toBeInTheDocument()

    const streamCalls = () => calls.filter((call) => call.method === 'POST' && STREAM_PATH.test(call.pathname))
    expect(streamCalls().length).toBe(1)
    expect(streamCalls()[0].body).toMatchObject({ message: 'Find me something spicy' })

    await user.click(within(conversation).getByRole('button', { name: 'Approve order' }))
    expect(await within(conversation).findByText('Your order is placed.')).toBeInTheDocument()
    expect(within(conversation).getByRole('heading', { name: 'Order placed' })).toBeInTheDocument()
    expect(within(conversation).queryByText('DUPLICATE SHOULD NOT APPEAR')).not.toBeInTheDocument()
    const trackLinks = within(conversation).getAllByRole('link', { name: 'Track order' })
    expect(trackLinks.some((link) => link.getAttribute('href') === '/orders/order-99')).toBe(true)

    expect(streamCalls().length).toBe(2)
    expect(streamCalls()[1].body).toMatchObject({ message: 'Yes, I approve this order.' })
    const firstId = (streamCalls()[0].body as { client_message_id: string }).client_message_id
    const secondId = (streamCalls()[1].body as { client_message_id: string }).client_message_id
    expect(firstId).not.toBe(secondId)
    await waitFor(() => expect(within(conversation).queryByRole('timer')).not.toBeInTheDocument())
  })

  it('requires a separate high-value acknowledgement with the exact backend message', async () => {
    const order = placedOrder({ id: 'order-hv', total_inr: 2400 })
    const routes = createRoutes('c3', (body) => {
      if (body.message === 'Yes, I understand the high value total of ₹2400 and confirm this order.') {
        return sse([
          { event: 'message_start', event_id: 'hv3-ms', data: { conversation_id: 'c3' } },
          { event: 'tool_call', event_id: 'hv3-tc', data: { tool: 'place_order', arguments: {} } },
          { event: 'tool_result', event_id: 'hv3-tr', data: { tool: 'place_order', ok: true, result: order } },
          {
            event: 'message_complete',
            event_id: 'hv3-mc',
            data: { text: 'Your high-value order is placed.', conversation_id: 'c3' },
          },
        ])
      }
      if (body.message === 'Yes, I approve this order.') {
        return sse([
          { event: 'message_start', event_id: 'hv2-ms', data: { conversation_id: 'c3' } },
          {
            event: 'message_complete',
            event_id: 'hv2-mc',
            data: {
              text: 'This order is ₹2,400. Please confirm the separate acknowledgement.',
              conversation_id: 'c3',
            },
          },
        ])
      }
      return sse([
        { event: 'message_start', event_id: 'hv1-ms', data: { conversation_id: 'c3' } },
        { event: 'assistant_delta', event_id: 'hv1-d', data: { text: 'This is a high-value order.' } },
        {
          event: 'approval_required',
          event_id: 'hv1-ar',
          data: approvalData({
            requires_high_value_ack: true,
            total_inr: 2400,
            summary: 'Restaurant: Chaat Hub 1\n1 x Party Platter — ₹2,400\nTotal: ₹2,400',
            warnings: ['High-value order: confirm the total of ₹2,400.'],
          }),
        },
        {
          event: 'message_complete',
          event_id: 'hv1-mc',
          data: { text: 'This order is ₹2,400. Do you approve?', conversation_id: 'c3' },
        },
      ])
    })
    const { calls, user } = renderApp({ route: '/genie', cart: HV_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })

    await sendChat(user, 'Order a party platter', conversation)
    expect(await within(conversation).findByRole('heading', { name: 'Review your order' })).toBeInTheDocument()
    expect(within(conversation).getByText('High-value order: ₹2,400')).toBeInTheDocument()
    expect(within(conversation).getByText('High-value order: confirm the total of ₹2,400.')).toBeInTheDocument()
    expect(within(conversation).queryByRole('checkbox')).not.toBeInTheDocument()

    await user.click(within(conversation).getByRole('button', { name: 'Approve order' }))
    expect(
      await within(conversation).findByRole('heading', { name: 'One more confirmation needed' }),
    ).toBeInTheDocument()
    expect(within(conversation).queryByRole('heading', { name: 'Order placed' })).not.toBeInTheDocument()
    expect(within(conversation).getByText(/First approval received/)).toBeInTheDocument()

    const checkbox = within(conversation).getByRole('checkbox', { name: /I understand the total is ₹2,400/i })
    expect(checkbox).not.toBeChecked()
    const confirmButton = within(conversation).getByRole('button', { name: 'Confirm high-value order' })
    expect(confirmButton).toBeDisabled()
    await user.click(checkbox)
    expect(checkbox).toBeChecked()
    expect(confirmButton).toBeEnabled()
    await user.click(confirmButton)

    expect(await within(conversation).findByText('Your high-value order is placed.')).toBeInTheDocument()
    expect(within(conversation).getByRole('heading', { name: 'Order placed' })).toBeInTheDocument()
    expect(
      within(conversation).getAllByRole('link', { name: 'Track order' }).some(
        (link) => link.getAttribute('href') === '/orders/order-hv',
      ),
    ).toBe(true)

    const streamCalls = calls.filter((call) => call.method === 'POST' && STREAM_PATH.test(call.pathname))
    expect(streamCalls.map((call) => (call.body as { message: string }).message)).toEqual([
      'Order a party platter',
      'Yes, I approve this order.',
      'Yes, I understand the high value total of ₹2400 and confirm this order.',
    ])
  })

  it('moves an expired approval to the expired state without an approve action', async () => {
    const routes = createRoutes('c4', () =>
      sse([
        { event: 'message_start', event_id: 'e-ms', data: { conversation_id: 'c4' } },
        {
          event: 'approval_required',
          event_id: 'e-ar',
          data: approvalData({ expires_at: new Date(Date.now() - 5000).toISOString() }),
        },
        {
          event: 'message_complete',
          event_id: 'e-mc',
          data: { text: 'Please review.', conversation_id: 'c4' },
        },
      ]),
    )
    const { user } = renderApp({ route: '/genie', cart: FULL_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })
    await sendChat(user, 'Order my cart', conversation)
    expect(
      await within(conversation).findByRole('heading', { name: 'Preview expired' }),
    ).toBeInTheDocument()
    expect(within(conversation).queryByRole('button', { name: 'Approve order' })).not.toBeInTheDocument()
    expect(within(conversation).getByRole('button', { name: /Ask for a new preview/i })).toBeInTheDocument()
    expect(within(conversation).queryByText(/Order placed/)).not.toBeInTheDocument()
  })

  it('shows blocked tool safety errors in plain language', async () => {
    const routes = createRoutes('c5', () =>
      sse([
        { event: 'message_start', event_id: 'b-ms', data: { conversation_id: 'c5' } },
        { event: 'tool_call', event_id: 'b-tc', data: { tool: 'add_to_cart', arguments: {} } },
        {
          event: 'tool_result',
          event_id: 'b-tr',
          data: {
            tool: 'add_to_cart',
            ok: false,
            error: { code: 'ALLERGEN_CONFLICT', message: 'Contains peanut' },
          },
        },
        {
          event: 'message_complete',
          event_id: 'b-mc',
          data: { text: "I didn't add that. It conflicts with your declared allergens.", conversation_id: 'c5' },
        },
      ]),
    )
    const { user } = renderApp({ route: '/genie', cart: FULL_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })
    await sendChat(user, 'Add that dish', conversation)
    expect(
      await within(conversation).findByText(
        'Blocked for your safety: This dish contains one of your declared allergens.',
      ),
    ).toBeInTheDocument()
    expect(within(conversation).getByText('Updating your cart')).toBeInTheDocument()
    expect(within(conversation).queryByRole('heading', { name: 'Review your order' })).not.toBeInTheDocument()
  })

  it('handles an interrupted stream and retries safely with the same client message id', async () => {
    let streamAttempts = 0
    const routes = createRoutes('c6', () => {
      streamAttempts += 1
      if (streamAttempts === 1) {
        return sse([
          { event: 'message_start', event_id: 'r1-ms', data: { conversation_id: 'c6' } },
          { event: 'assistant_delta', event_id: 'r1-d', data: { text: 'Partial reply' } },
        ])
      }
      return sse([
        { event: 'message_start', event_id: 'r2-ms', data: { conversation_id: 'c6' } },
        { event: 'assistant_delta', event_id: 'r2-d', data: { text: 'Complete reply' } },
        {
          event: 'message_complete',
          event_id: 'r2-mc',
          data: { text: 'All sorted.', conversation_id: 'c6' },
        },
      ])
    })
    const { calls, user } = renderApp({ route: '/genie', cart: FULL_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })
    await sendChat(user, 'Find snacks', conversation)

    expect(
      await within(conversation).findByText(
        'The assistant response was interrupted. Check your cart or orders before you retry.',
      ),
    ).toBeInTheDocument()
    await user.click(within(conversation).getByRole('button', { name: 'Retry safely' }))
    expect(await within(conversation).findByText('All sorted.')).toBeInTheDocument()
    expect(within(conversation).queryByText('Partial reply')).not.toBeInTheDocument()
    expect(within(conversation).getAllByText('Find snacks').length).toBe(1)

    const streamCalls = calls.filter((call) => call.method === 'POST' && STREAM_PATH.test(call.pathname))
    expect(streamCalls.length).toBe(2)
    const first = streamCalls[0].body as { message: string; client_message_id: string }
    const second = streamCalls[1].body as { message: string; client_message_id: string }
    expect(second.message).toBe(first.message)
    expect(second.client_message_id).toBe(first.client_message_id)
  })

  it('shows the honest configuration message when the LLM endpoint returns 503', async () => {
    const routes: MockRoute[] = [
      { method: 'POST', path: '/api/agent/conversations', handler: json({ conversation_id: 'c7' }) },
      {
        method: 'POST',
        path: STREAM_PATH,
        handler: errorEnvelope('LLM_NOT_CONFIGURED', 'The assistant provider is not configured', 503),
      },
    ]
    const { user } = renderApp({ route: '/genie', cart: FULL_CART, routes })
    const conversation = await screen.findByRole('region', { name: 'Genie conversation' })
    await sendChat(user, 'Find dinner', conversation)
    expect(
      await within(conversation).findByText(
        'Genie is not configured on this server yet. You can still browse menus and place orders from your cart.',
      ),
    ).toBeInTheDocument()
    expect(within(conversation).getByText('Find dinner')).toBeInTheDocument()
    expect(within(conversation).queryByRole('button', { name: 'Retry safely' })).not.toBeInTheDocument()
    expect(within(conversation).getByRole('button', { name: 'Dismiss' })).toBeInTheDocument()
  })
})
