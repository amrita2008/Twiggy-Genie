import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import { TEST_USER, renderApp } from '../test/renderApp'
import type { GroupOrderPreviewResponse, GroupOrderResponse, Order } from '../types/api'

const GROUP_ID = 'g1'

function makeGroup(overrides: Partial<GroupOrderResponse> = {}): GroupOrderResponse {
  return {
    group_order_id: GROUP_ID,
    status: 'closed',
    host_user_id: TEST_USER.user_id,
    is_host: true,
    participants: [
      { user_id: TEST_USER.user_id, role: 'host', joined_at: new Date().toISOString() },
      {
        user_id: '22222222-2222-2222-2222-222222222222',
        role: 'participant',
        joined_at: new Date().toISOString(),
      },
    ],
    items: [
      {
        id: 'item-1',
        dish_id: 'D0001',
        dish_name: 'Group Dosa',
        qty: 2,
        added_by_user_id: TEST_USER.user_id,
        unit_price_inr: 120,
        line_total_inr: 240,
        spice_level: 2,
        kind: 'veg',
      },
    ],
    total_inr: 240,
    created_at: new Date().toISOString(),
    order_id: null,
    ...overrides,
  }
}

function makePreview(
  overrides: Partial<GroupOrderPreviewResponse> = {},
): GroupOrderPreviewResponse {
  return {
    group_order_id: GROUP_ID,
    confirmation_id: 'group-conf-1',
    expires_at: new Date(Date.now() + 5 * 60 * 1000).toISOString(),
    summary:
      'Restaurant: Group Kitchen\nHost: 2 x Group Dosa — ₹240\nTotal: ₹240\nDeliver to: 12 Berry Lane\nETA: 20 min',
    subtotal_inr: 240,
    total_inr: 240,
    eta_min: 20,
    delivery_address: '12 Berry Lane',
    budget_inr: 500,
    over_budget: false,
    amount_over_inr: 0,
    requires_high_value_ack: false,
    warnings: [],
    item_count: 1,
    participants: 2,
    instructions_for_assistant: 'Show this group summary to the organizer.',
    ...overrides,
  }
}

function makeOrder(overrides: Partial<Order> = {}): Order {
  return {
    id: 'group-order-1',
    restaurant_id: 'R001',
    restaurant_name: 'Group Kitchen',
    status: 'PLACED',
    total_inr: 240,
    eta_min: 20,
    eta_minutes_remaining: 20,
    delivery_address: '12 Berry Lane',
    placed_at: new Date().toISOString(),
    cancelled_at: null,
    items: [
      {
        dish_id: 'D0001',
        name: 'Group Dosa',
        qty: 2,
        unit_price_inr: 120,
        line_total_inr: 240,
        user_id: TEST_USER.user_id,
      },
    ],
    history: [{ status: 'PLACED', at: new Date().toISOString() }],
    group_order_id: GROUP_ID,
    ...overrides,
  } as Order
}

describe('GroupOrderPage placement flow', () => {
  it('previews, requires explicit approval and shows success only after backend confirmation', async () => {
    let serverGroup = makeGroup()
    const { calls, user } = renderApp({
      route: `/group-order/${GROUP_ID}`,
      routes: [
        {
          method: 'GET',
          path: `/api/group-orders/${GROUP_ID}`,
          handler: () => json(serverGroup),
        },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/preview`,
          handler: json(makePreview()),
        },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/place`,
          handler: () => {
            serverGroup = makeGroup({ status: 'placed', order_id: 'group-order-1' })
            return json(makeOrder())
          },
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your group order' })
    await user.click(screen.getByRole('button', { name: 'Preview group order' }))
    expect(await screen.findByText('Exact server summary')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Group order placed' })).not.toBeInTheDocument()

    const placeButton = screen.getByRole('button', { name: 'Place group order' })
    expect(placeButton).toBeDisabled()
    const approval = screen.getByRole('checkbox', { name: /I approve placing this group order/i })
    await user.click(approval)
    expect(placeButton).toBeEnabled()
    expect(calls.some((call) => call.pathname === `/api/group-orders/${GROUP_ID}/place`)).toBe(false)

    await user.click(placeButton)
    expect(
      await screen.findByRole('heading', { name: 'Group order placed' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Track order' })).toHaveAttribute(
      'href',
      '/orders/group-order-1',
    )
    const placeCall = calls.find((call) => call.pathname === `/api/group-orders/${GROUP_ID}/place`)
    expect(placeCall?.body).toEqual({ confirmation_id: 'group-conf-1', approve: true })
    await waitFor(() => expect(serverGroup.status).toBe('placed'))
  })

  it('requires a separate high-value acknowledgement with the exact total', async () => {
    const { calls, user } = renderApp({
      route: `/group-order/${GROUP_ID}`,
      routes: [
        { method: 'GET', path: `/api/group-orders/${GROUP_ID}`, handler: json(makeGroup()) },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/preview`,
          handler: json(
            makePreview({
              total_inr: 2001,
              subtotal_inr: 2001,
              requires_high_value_ack: true,
              warnings: ['Total is above ₹2000; a separate explicit high-value acknowledgement with the exact total is required.'],
            }),
          ),
        },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/place`,
          handler: json(makeOrder({ total_inr: 2001 })),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your group order' })
    await user.click(screen.getByRole('button', { name: 'Preview group order' }))
    expect(await screen.findByText('High-value group order: ₹2,001')).toBeInTheDocument()

    const placeButton = screen.getByRole('button', { name: 'Place high-value group order' })
    const approval = screen.getByRole('checkbox', { name: /I approve placing this group order/i })
    const highValue = screen.getByRole('checkbox', {
      name: /I separately acknowledge the exact total of ₹2,001/i,
    })
    await user.click(approval)
    expect(placeButton).toBeDisabled()
    expect(calls.some((call) => call.pathname === `/api/group-orders/${GROUP_ID}/place`)).toBe(false)

    await user.click(highValue)
    expect(placeButton).toBeEnabled()
    await user.click(placeButton)
    expect(
      await screen.findByRole('heading', { name: 'Group order placed' }),
    ).toBeInTheDocument()
    const placeCall = calls.find((call) => call.pathname === `/api/group-orders/${GROUP_ID}/place`)
    expect(placeCall?.body).toEqual({
      confirmation_id: 'group-conf-1',
      approve: true,
      acknowledge_high_value_total_inr: 2001,
    })
  })

  it('shows the backend rejection and does not show success when placement fails', async () => {
    const { user } = renderApp({
      route: `/group-order/${GROUP_ID}`,
      routes: [
        { method: 'GET', path: `/api/group-orders/${GROUP_ID}`, handler: json(makeGroup()) },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/preview`,
          handler: json(makePreview()),
        },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/place`,
          handler: errorEnvelope(
            'CONFIRMATION_CART_CHANGED',
            'Cart changed after preview',
            409,
          ),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your group order' })
    await user.click(screen.getByRole('button', { name: 'Preview group order' }))
    await screen.findByText('Exact server summary')
    await user.click(screen.getByRole('checkbox', { name: /I approve placing this group order/i }))
    await user.click(screen.getByRole('button', { name: 'Place group order' }))

    expect(
      await screen.findByText(
        'The group order changed after the preview. Preview again before placing.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Group order placed' })).not.toBeInTheDocument()
  })

  it('does not show host placement controls to a participant', async () => {
    renderApp({
      route: `/group-order/${GROUP_ID}`,
      routes: [
        {
          method: 'GET',
          path: `/api/group-orders/${GROUP_ID}`,
          handler: json(
            makeGroup({
              is_host: false,
              host_user_id: '22222222-2222-2222-2222-222222222222',
            }),
          ),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Group order' })
    expect(screen.queryByRole('button', { name: 'Preview group order' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: /I approve/i })).not.toBeInTheDocument()
  })

  it('creates a group with a selected city and restaurant and copies the secure invite link', async () => {
    const activeGroup = makeGroup({
      group_order_id: 'g-new',
      status: 'active',
      restaurant: { id: 'R001', name: 'Chaat Hub 1', city: 'Bengaluru', is_open: true },
      invite: {
        token: 'secure-token',
        expires_at: new Date(Date.now() + 86400000).toISOString(),
        revoked_at: null,
        url: 'https://example.test/group-order/join/secure-token',
      },
      participants: [
        {
          user_id: TEST_USER.user_id,
          role: 'host',
          label: 'Host',
          joined_at: new Date().toISOString(),
        },
      ],
      items: [],
      total_inr: 0,
    })
    const { calls, user } = renderApp({
      route: '/group-order',
      routes: [
        {
          method: 'GET',
          path: '/api/restaurants?city=Bengaluru&limit=25',
          handler: json({
            results: [
              {
                restaurant_id: 'R001',
                name: 'Chaat Hub 1',
                cuisines: ['Street Food'],
                rating: 4.5,
                is_open: true,
                distance_km: 1.2,
                eta_min: 20,
                description_clean: null,
                matching_dishes: [],
              },
            ],
            hidden_for_safety: 0,
            hidden_unverified: 0,
            applied_profile: { diet: 'veg', allergens: ['peanut'] },
          }),
        },
        {
          method: 'POST',
          path: '/api/group-orders',
          handler: json({
            group_order_id: 'g-new',
            token: 'secure-token',
            status: 'active',
            host_user_id: TEST_USER.user_id,
            created_at: new Date().toISOString(),
            token_expires_at: new Date(Date.now() + 86400000).toISOString(),
            invite_url: 'https://example.test/group-order/join/secure-token',
            restaurant: { id: 'R001', name: 'Chaat Hub 1', city: 'Bengaluru', is_open: true },
          }),
        },
        {
          method: 'GET',
          path: '/api/restaurants/R001/menu',
          handler: json({
            restaurant: {
              id: 'R001',
              name: 'Chaat Hub 1',
              is_open: true,
              eta_min: 20,
              description_clean: null,
            },
            dishes: [],
            hidden_for_safety: 0,
            hidden_unverified: 0,
          }),
        },
        {
          method: 'GET',
          path: '/api/group-orders/g-new',
          handler: json(activeGroup),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Start a new group order' })
    await screen.findByRole('radio')
    const writeText = vi.spyOn(navigator.clipboard, 'writeText')
    await user.click(screen.getByRole('button', { name: 'Create group order' }))

    expect(await screen.findByRole('heading', { name: 'Your group order' })).toBeInTheDocument()
    const createCall = calls.find(
      (call) => call.method === 'POST' && call.pathname === '/api/group-orders',
    )
    expect(createCall?.body).toEqual({ restaurant_id: 'R001', city: 'Bengaluru' })
    const inviteField = screen.getByLabelText('Invitation link') as HTMLInputElement
    expect(inviteField.value).toContain('/group-order/join/secure-token')
    await user.click(screen.getByRole('button', { name: /Copy invite link/i }))
    expect(await screen.findByRole('button', { name: 'Copied!' })).toBeInTheDocument()
    expect(writeText).toHaveBeenCalledWith(
      expect.stringContaining('/group-order/join/secure-token'),
    )
  })

  it('joins from an invitation link and shows the restaurant and attributed cart', async () => {
    const participantGroup = makeGroup({
      status: 'active',
      host_user_id: '22222222-2222-2222-2222-222222222222',
      is_host: false,
      participants: [
        {
          user_id: '22222222-2222-2222-2222-222222222222',
          role: 'host',
          label: 'Host',
          joined_at: new Date().toISOString(),
        },
        {
          user_id: TEST_USER.user_id,
          role: 'participant',
          label: 'Participant 2',
          joined_at: new Date().toISOString(),
        },
      ],
      items: [
        {
          id: 'item-1',
          dish_id: 'D0001',
          dish_name: 'Pani Puri',
          qty: 2,
          added_by_user_id: '22222222-2222-2222-2222-222222222222',
          added_by_label: 'Host',
          unit_price_inr: 120,
          line_total_inr: 240,
          spice_level: 2,
          kind: 'veg',
        },
      ],
      restaurant: { id: 'R001', name: 'Group Kitchen', city: 'Bengaluru', is_open: true },
      total_inr: 240,
    })
    const { calls } = renderApp({
      route: '/group-order/join/invite-token',
      routes: [
        {
          method: 'POST',
          path: '/api/group-orders/join',
          handler: json({ group_order_id: GROUP_ID, joined: true }),
        },
        {
          method: 'GET',
          path: `/api/group-orders/${GROUP_ID}`,
          handler: json(participantGroup),
        },
        {
          method: 'GET',
          path: '/api/restaurants/R001/menu',
          handler: json({
            restaurant: {
              id: 'R001',
              name: 'Group Kitchen',
              is_open: true,
              eta_min: 20,
              description_clean: null,
            },
            dishes: [],
            hidden_for_safety: 0,
            hidden_unverified: 0,
          }),
        },
      ],
    })

    expect(await screen.findByRole('heading', { name: 'Group order' })).toBeInTheDocument()
    const joinCall = calls.find(
      (call) => call.method === 'POST' && call.pathname === '/api/group-orders/join',
    )
    expect(joinCall?.body).toEqual({ token: 'invite-token' })
    expect(screen.getAllByText(/Group Kitchen/).length).toBeGreaterThan(0)
    expect(screen.getByText('Host — Pani Puri × 2')).toBeInTheDocument()
    expect(screen.getByText(/Participant 2/)).toBeInTheDocument()
  })

  it('sends an unauthenticated invitation visitor to login and keeps the return path', async () => {
    renderApp({ authenticated: false, route: '/group-order/join/invite-token' })
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
    const signupLink = screen.getByRole('link', { name: /Create an account/i })
    expect(signupLink.getAttribute('href')).toContain(
      encodeURIComponent('/group-order/join/invite-token'),
    )
  })

  it('lets a participant add a quantity from the menu and lets the host remove another contribution', async () => {
    const groupWithGuestItem = makeGroup({
      status: 'active',
      restaurant: { id: 'R001', name: 'Group Kitchen', city: 'Bengaluru', is_open: true },
      participants: [
        {
          user_id: TEST_USER.user_id,
          role: 'host',
          label: 'Host',
          joined_at: new Date().toISOString(),
        },
        {
          user_id: '22222222-2222-2222-2222-222222222222',
          role: 'participant',
          label: 'Participant 2',
          joined_at: new Date().toISOString(),
        },
      ],
      items: [
        {
          id: 'item-guest',
          dish_id: 'D0002',
          dish_name: 'Group Dosa',
          qty: 1,
          added_by_user_id: '22222222-2222-2222-2222-222222222222',
          added_by_label: 'Participant 2',
          unit_price_inr: 120,
          line_total_inr: 120,
          spice_level: 2,
          kind: 'veg',
        },
      ],
      total_inr: 120,
    })
    const { calls, user } = renderApp({
      route: `/group-order/${GROUP_ID}`,
      routes: [
        {
          method: 'GET',
          path: `/api/group-orders/${GROUP_ID}`,
          handler: json(groupWithGuestItem),
        },
        {
          method: 'GET',
          path: '/api/restaurants/R001/menu',
          handler: json({
            restaurant: {
              id: 'R001',
              name: 'Group Kitchen',
              is_open: true,
              eta_min: 20,
              description_clean: null,
            },
            dishes: [
              {
                dish_id: 'D0001',
                name: 'Pani Puri',
                price_inr: 50,
                spice_level: 2,
                kind: 'veg',
                jain_friendly: false,
                prep_time_min: 5,
                allergen_info: 'verified',
                allergens: [],
                vegan_compatible: true,
                description_clean: null,
                safe_for_you: true,
              },
            ],
            hidden_for_safety: 0,
            hidden_unverified: 0,
          }),
        },
        {
          method: 'POST',
          path: `/api/group-orders/${GROUP_ID}/items`,
          handler: json({ group_order_id: GROUP_ID, item_id: 'item-new', added: true }),
        },
        {
          method: 'DELETE',
          path: `/api/group-orders/${GROUP_ID}/items/item-guest`,
          handler: json({ removed: true }),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your group order' })
    const quantity = await screen.findByLabelText('Quantity for Pani Puri')
    await user.click(quantity)
    await user.keyboard('2')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    const addCall = calls.find(
      (call) => call.method === 'POST' && call.pathname === `/api/group-orders/${GROUP_ID}/items`,
    )
    expect(addCall?.body).toEqual({ dish_id: 'D0001', qty: 2 })

    await user.click(
      screen.getByRole('button', { name: 'Remove Group Dosa added by Participant 2' }),
    )
    expect(
      calls.some(
        (call) =>
          call.method === 'DELETE' &&
          call.pathname === `/api/group-orders/${GROUP_ID}/items/item-guest`,
      ),
    ).toBe(true)
  })
})
