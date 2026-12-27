import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  CheckCircle2,
  Clock,
  Copy,
  Link2,
  MapPin,
  RefreshCw,
  Store,
  TriangleAlert,
  Users,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { ApiError, apiUrl, groupOrderApi, restaurantsApi, userFacingError } from '../lib/api'
import { CITIES, formatClock, formatDateTime, formatInr } from '../lib/format'
import type {
  GroupOrderPreviewResponse,
  GroupOrderResponse,
  MenuResponse,
  Order,
  RestaurantResult,
} from '../types/api'
import { Button } from '../components/Button'
import { QuantityStepper } from '../components/QuantityStepper'
import { EmptyState, ErrorState, InlineAlert, Spinner } from '../components/States'

const PLACE_ERROR_COPY: Record<string, string> = {
  APPROVAL_REQUIRED: 'Tick the explicit approval before placing this group order.',
  HIGH_VALUE_ACK_REQUIRED:
    'Tick the separate high-value acknowledgement with the exact total before placing.',
  HIGH_VALUE_ACK_MISMATCH:
    'The acknowledged total does not match the current total. Preview the group order again.',
  CONFIRMATION_EXPIRED: 'This group preview expired. Preview again to continue.',
  CONFIRMATION_CART_CHANGED:
    'The group order changed after the preview. Preview again before placing.',
  CONFIRMATION_USED:
    'This group confirmation was already used. Open the placed order for the result.',
  GROUP_ORDER_ALREADY_PLACED: 'This group order was already placed.',
  CONFIRMATION_NOT_FOUND: 'This confirmation is no longer available. Preview again.',
  RESTAURANT_CLOSED: 'The restaurant is closed right now, so the order cannot be placed.',
  DIET_CONFLICT: 'A participant profile conflicts with an item in this group order.',
  ALLERGEN_CONFLICT: 'A participant allergen conflicts with an item in this group order.',
  ALLERGEN_DATA_UNVERIFIED: 'Some allergen data is unverified for a participant.',
  BUDGET_EXCEEDED: 'The group total exceeds the enforcement budget.',
}

function groupSignature(group: GroupOrderResponse): string {
  const items = group.items
    .map((item) => `${item.id}:${item.qty}:${item.unit_price_inr}:${item.added_by_user_id ?? ''}`)
    .join(',')
  return `${group.status}:${group.total_inr}:${group.restaurant?.id ?? ''}:${items}`
}

function tokenFromInput(value: string): string {
  const trimmed = value.trim()
  if (!trimmed) return ''
  const marker = '/group-order/join/'
  const markerIndex = trimmed.indexOf(marker)
  if (markerIndex >= 0) {
    return trimmed.slice(markerIndex + marker.length).split(/[?#]/)[0]
  }
  return trimmed
}

function labelFor(group: GroupOrderResponse, userId: string | null): string {
  if (!userId) return 'Participant'
  const participant = group.participants.find((item) => item.user_id === userId)
  if (participant?.label) return participant.label
  if (userId === group.host_user_id) return 'Host'
  const guests = group.participants.filter((item) => item.user_id !== group.host_user_id)
  const index = guests.findIndex((item) => item.user_id === userId)
  return index >= 0 ? `Participant ${index + 2}` : 'Participant'
}

function initialsFor(label: string): string {
  const parts = label.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

function ParticipantAvatar({ label, isHost }: { label: string; isHost: boolean }) {
  return (
    <span
      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-xs font-extrabold ${
        isHost ? 'bg-berry text-cream' : 'bg-ivory text-burgundy'
      }`}
      aria-hidden="true"
    >
      {initialsFor(label)}
    </span>
  )
}

export function GroupOrderPage() {
  const { profile } = useAuth()
  const navigate = useNavigate()
  const params = useParams<{ groupId?: string; token?: string }>()

  const [group, setGroup] = useState<GroupOrderResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [joining, setJoining] = useState(false)
  const [joinToken, setJoinToken] = useState(params.token ?? '')
  const [closing, setClosing] = useState(false)
  const [copied, setCopied] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [inviteBusy, setInviteBusy] = useState<'rotate' | 'revoke' | null>(null)

  const [createCity, setCreateCity] = useState(profile?.city ?? 'Bengaluru')
  const [restaurants, setRestaurants] = useState<RestaurantResult[]>([])
  const [restaurantsLoading, setRestaurantsLoading] = useState(false)
  const [restaurantsError, setRestaurantsError] = useState<string | null>(null)
  const [selectedRestaurantId, setSelectedRestaurantId] = useState('')

  const [menu, setMenu] = useState<MenuResponse | null>(null)
  const [menuLoading, setMenuLoading] = useState(false)
  const [menuError, setMenuError] = useState<string | null>(null)
  const [menuQty, setMenuQty] = useState<Record<string, number>>({})
  const [itemBusy, setItemBusy] = useState<string | null>(null)

  const [preview, setPreview] = useState<GroupOrderPreviewResponse | null>(null)
  const [previewSignature, setPreviewSignature] = useState<string | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [approveChecked, setApproveChecked] = useState(false)
  const [highValueChecked, setHighValueChecked] = useState(false)
  const [placing, setPlacing] = useState(false)
  const [placeError, setPlaceError] = useState<string | null>(null)
  const [existingOrderId, setExistingOrderId] = useState<string | null>(null)
  const [placedOrder, setPlacedOrder] = useState<Order | null>(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (profile?.city && !params.groupId) {
      setCreateCity((current) => current || profile.city)
    }
  }, [profile?.city, params.groupId])

  const loadGroup = useCallback(async (id: string, silent = false) => {
    if (!silent) setLoading(true)
    setError(null)
    try {
      const response = await groupOrderApi.get(id)
      setGroup(response)
    } catch (caught) {
      setError(userFacingError(caught))
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  useEffect(() => {
    const id = params.groupId
    if (id) {
      void loadGroup(id)
    } else {
      setLoading(false)
    }
  }, [params.groupId, loadGroup])

  // Open invitation links join automatically after authentication returns to the route.
  useEffect(() => {
    const token = params.token
    if (!token || params.groupId) return
    let active = true
    setJoining(true)
    setLoading(true)
    setActionError(null)
    setError(null)
    groupOrderApi
      .join(token)
      .then((response) => {
        if (!active) return
        setJoining(false)
        navigate(`/group-order/${response.group_order_id}`, { replace: true })
      })
      .catch((caught) => {
        if (!active) return
        setJoining(false)
        setLoading(false)
        setError(userFacingError(caught))
      })
    return () => {
      active = false
    }
  }, [params.token, params.groupId, navigate])

  const showingCreateScreen = !params.groupId && !params.token

  useEffect(() => {
    if (!showingCreateScreen) return
    const controller = new AbortController()
    let active = true
    setRestaurantsLoading(true)
    setRestaurantsError(null)
    restaurantsApi
      .search({ city: createCity, include_closed: false, limit: 25 }, controller.signal)
      .then((response) => {
        if (!active) return
        setRestaurants(response.results)
        setSelectedRestaurantId((current) =>
          response.results.some((item) => item.restaurant_id === current)
            ? current
            : (response.results[0]?.restaurant_id ?? ''),
        )
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        if (active) setRestaurantsError(userFacingError(caught))
      })
      .finally(() => {
        if (active) setRestaurantsLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [showingCreateScreen, createCity])

  const restaurantId = group?.restaurant?.id ?? ''

  useEffect(() => {
    if (!restaurantId) {
      setMenu(null)
      setMenuError(null)
      return
    }
    if (menu?.restaurant.id === restaurantId) return
    const controller = new AbortController()
    let active = true
    setMenuLoading(true)
    setMenuError(null)
    restaurantsApi
      .menu(restaurantId, controller.signal)
      .then((response) => {
        if (active) setMenu(response)
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        if (active) setMenuError(userFacingError(caught))
      })
      .finally(() => {
        if (active) setMenuLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [restaurantId, menu?.restaurant.id])

  useEffect(() => {
    if (!preview) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [preview])

  // Subscribe to server-sent group updates. The browser EventSource
  // reconnects automatically; identical payloads are ignored to avoid
  // duplicate renders.
  useEffect(() => {
    const id = params.groupId
    if (!id || typeof EventSource === 'undefined') return
    const source = new EventSource(apiUrl(`/api/group-orders/${id}/stream`), {
      withCredentials: true,
    })
    let lastPayload = ''
    source.addEventListener('group_update', (event) => {
      const payload = (event as MessageEvent<string>).data
      if (!payload || payload === lastPayload) return
      lastPayload = payload
      void loadGroup(id, true)
    })
    return () => source.close()
  }, [params.groupId, loadGroup])

  async function createGroup() {
    if (!selectedRestaurantId) return
    setCreating(true)
    setActionError(null)
    try {
      const response = await groupOrderApi.create({
        restaurant_id: selectedRestaurantId,
        city: createCity,
      })
      navigate(`/group-order/${response.group_order_id}`)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setCreating(false)
    }
  }

  async function joinGroup(tokenOverride?: string) {
    const token = tokenFromInput(tokenOverride ?? joinToken)
    if (!token) return
    setJoining(true)
    setActionError(null)
    try {
      const response = await groupOrderApi.join(token)
      navigate(`/group-order/${response.group_order_id}`)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setJoining(false)
    }
  }

  async function closeGroup() {
    if (!group) return
    setClosing(true)
    setActionError(null)
    try {
      await groupOrderApi.close(group.group_order_id)
      await loadGroup(group.group_order_id)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setClosing(false)
    }
  }

  async function previewGroup() {
    if (!group) return
    setPreviewLoading(true)
    setPreviewError(null)
    setPlaceError(null)
    setExistingOrderId(null)
    setApproveChecked(false)
    setHighValueChecked(false)
    try {
      const response = await groupOrderApi.preview(group.group_order_id)
      setPreview(response)
      setPreviewSignature(groupSignature(group))
      setNow(Date.now())
    } catch (caught) {
      setPreviewError(userFacingError(caught))
      setPreview(null)
      setPreviewSignature(null)
    } finally {
      setPreviewLoading(false)
    }
  }

  async function placeGroupOrder() {
    if (!group || !preview || !approveChecked) return
    if (preview.requires_high_value_ack && !highValueChecked) return
    setPlacing(true)
    setPlaceError(null)
    setExistingOrderId(null)
    try {
      const order = await groupOrderApi.place(
        group.group_order_id,
        preview.confirmation_id,
        true,
        preview.requires_high_value_ack ? preview.total_inr : undefined,
      )
      setPlacedOrder(order)
      setPreview(null)
      setPreviewSignature(null)
      await loadGroup(group.group_order_id, true)
    } catch (caught) {
      if (caught instanceof ApiError) {
        const message = PLACE_ERROR_COPY[caught.code] ?? userFacingError(caught)
        setPlaceError(message)
        const existing = caught.details.existing_order_id
        if (
          (caught.code === 'CONFIRMATION_USED' ||
            caught.code === 'GROUP_ORDER_ALREADY_PLACED') &&
          typeof existing === 'string'
        ) {
          setExistingOrderId(existing)
        }
        if (caught.code === 'CONFIRMATION_EXPIRED' || caught.code === 'CONFIRMATION_CART_CHANGED') {
          setPreviewSignature(null)
        }
      } else {
        setPlaceError(userFacingError(caught))
      }
    } finally {
      setPlacing(false)
    }
  }

  async function addDish(dishId: string) {
    if (!group) return
    const qty = menuQty[dishId] ?? 1
    setItemBusy(dishId)
    setActionError(null)
    try {
      await groupOrderApi.addItem(group.group_order_id, dishId, qty)
      setMenuQty((current) => ({ ...current, [dishId]: 1 }))
      await loadGroup(group.group_order_id, true)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setItemBusy(null)
    }
  }

  async function updateItem(itemId: string, qty: number) {
    if (!group) return
    setItemBusy(itemId)
    setActionError(null)
    try {
      await groupOrderApi.updateItem(group.group_order_id, itemId, qty)
      await loadGroup(group.group_order_id, true)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setItemBusy(null)
    }
  }

  async function removeItem(itemId: string) {
    if (!group) return
    setItemBusy(itemId)
    setActionError(null)
    try {
      await groupOrderApi.removeItem(group.group_order_id, itemId)
      await loadGroup(group.group_order_id, true)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setItemBusy(null)
    }
  }

  function inviteLink(): string | null {
    if (!group?.invite) return null
    if (group.invite.token) {
      return `${window.location.origin}/group-order/join/${group.invite.token}`
    }
    return group.invite.url || null
  }

  async function copyInviteLink() {
    const link = inviteLink()
    if (!link) return
    try {
      await navigator.clipboard.writeText(link)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setActionError('Could not copy the link. Copy it from the field instead.')
    }
  }

  async function rotateInvite() {
    if (!group) return
    setInviteBusy('rotate')
    setActionError(null)
    try {
      const response = await groupOrderApi.rotateInvite(group.group_order_id)
      setGroup((current) => (current ? { ...current, invite: response } : current))
      setCopied(false)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setInviteBusy(null)
    }
  }

  async function revokeInvite() {
    if (!group) return
    setInviteBusy('revoke')
    setActionError(null)
    try {
      await groupOrderApi.revokeInvite(group.group_order_id)
      await loadGroup(group.group_order_id, true)
    } catch (caught) {
      setActionError(userFacingError(caught))
    } finally {
      setInviteBusy(null)
    }
  }

  // Create / join screen when no group or invitation selected.
  if (showingCreateScreen) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-6 sm:px-6">
        <h1 className="text-3xl font-semibold">Group ordering</h1>
        <p className="mt-2 text-sm text-muted">
          Start a shared cart with friends. Everyone adds items, you review and place the order.
        </p>

        {actionError ? <InlineAlert tone="error">{actionError}</InlineAlert> : null}

        <div className="mt-6 space-y-6">
          <div className="card p-5">
            <h2 className="font-display text-lg font-semibold">Start a new group order</h2>
            <p className="mt-1 text-sm text-muted">
              Pick a city and restaurant. You become the host and can share the link with friends.
            </p>

            <div className="mt-4">
              <label htmlFor="group-city" className="label">
                City
              </label>
              <select
                id="group-city"
                value={createCity}
                onChange={(event) => setCreateCity(event.target.value)}
                className="input"
              >
                {CITIES.map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </div>

            <div className="mt-4">
              <span className="label">Restaurant</span>
              {restaurantsError ? (
                <div className="mt-2">
                  <InlineAlert tone="error">{restaurantsError}</InlineAlert>
                </div>
              ) : restaurantsLoading ? (
                <Spinner label="Loading restaurants" />
              ) : restaurants.length === 0 ? (
                <EmptyState
                  title="No restaurants found"
                  message="Try another city or check back when restaurants are open."
                />
              ) : (
                <ul className="mt-2 space-y-2" aria-label="Restaurants">
                  {restaurants.map((restaurant) => (
                    <li key={restaurant.restaurant_id}>
                      <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-white p-3 text-sm hover:border-berry/30">
                        <input
                          type="radio"
                          name="group-restaurant"
                          className="mt-1 h-4 w-4 accent-magenta"
                          checked={selectedRestaurantId === restaurant.restaurant_id}
                          onChange={() => setSelectedRestaurantId(restaurant.restaurant_id)}
                        />
                        <span className="min-w-0">
                          <span className="block font-semibold">{restaurant.name}</span>
                          <span className="block text-xs text-muted">
                            {restaurant.cuisines.join(' · ')} · {restaurant.eta_min} min ·{' '}
                            {restaurant.is_open ? 'Open now' : 'Closed'}
                          </span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <Button
              className="mt-4"
              loading={creating}
              disabled={!selectedRestaurantId}
              onClick={() => void createGroup()}
            >
              Create group order
            </Button>
          </div>

          <div className="card p-5">
            <h2 className="font-display text-lg font-semibold">Join a group order</h2>
            <p className="mt-1 text-sm text-muted">
              Paste the invitation token or link you received.
            </p>
            <label htmlFor="group-join-token" className="sr-only">
              Invitation token or link
            </label>
            <div className="mt-3 flex gap-2">
              <input
                id="group-join-token"
                type="text"
                value={joinToken}
                onChange={(e) => setJoinToken(e.target.value)}
                placeholder="Invitation token or link"
                className="input flex-1"
              />
              <Button loading={joining} onClick={() => void joinGroup()}>
                Join
              </Button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (loading || (params.token && joining && !group)) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6">
        <Spinner label={params.token ? 'Joining group order' : 'Loading group order'} />
      </div>
    )
  }

  if (error || !group) {
    const message = error ?? actionError ?? 'Group order not found'
    const retry = params.token
      ? () => {
          setError(null)
          setActionError(null)
          setLoading(true)
          void groupOrderApi
            .join(params.token ?? '')
            .then((response) => navigate(`/group-order/${response.group_order_id}`, { replace: true }))
            .catch((caught) => {
              setError(userFacingError(caught))
              setLoading(false)
            })
        }
      : () => {
          if (params.groupId) void loadGroup(params.groupId)
        }
    return (
      <div className="mx-auto max-w-4xl px-4 py-6 sm:px-6">
        <ErrorState message={message} onRetry={retry} />
        <div className="mt-4 text-center">
          <Link to="/group-order" className="text-sm font-semibold text-berry hover:underline">
            Go to group orders
          </Link>
        </div>
      </div>
    )
  }

  const isHost = group.is_host
  const currentSignature = groupSignature(group)
  const stale = preview !== null && previewSignature !== currentSignature
  const expiresAtMs = preview ? new Date(preview.expires_at).getTime() : 0
  const secondsLeft = preview ? Math.max(0, Math.floor((expiresAtMs - now) / 1000)) : 0
  const expired = Boolean(preview) && secondsLeft <= 0
  const placedResult = placedOrder
  const placedOrderId = placedResult?.id ?? group.order_id ?? null
  const invite = group.invite ?? null
  const link = inviteLink()
  const canHostRemove = isHost && (group.status === 'active' || group.status === 'closed')

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="section-eyebrow">Collaborative group order</p>
          <h1 className="mt-1 text-2xl font-semibold">
            {isHost ? 'Your group order' : 'Group order'}
          </h1>
          <p className="mt-1 inline-flex items-center gap-1.5 text-xs font-medium text-muted">
            <Users size={13} className="text-berry" aria-hidden="true" />
            {group.participants.length} participant{group.participants.length === 1 ? '' : 's'} · {group.items.length} item{group.items.length === 1 ? '' : 's'} in shared cart
          </p>
          {group.restaurant ? (
            <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted">
              <Store size={15} className="text-berry" aria-hidden="true" />
              <span className="font-semibold text-ink">{group.restaurant.name}</span>
              <span aria-hidden="true">·</span>
              <span className="inline-flex items-center gap-1">
                <MapPin size={13} aria-hidden="true" /> {group.restaurant.city}
              </span>
              <span aria-hidden="true">·</span>
              <span>{group.restaurant.is_open ? 'Open now' : 'Closed'}</span>
            </p>
          ) : null}
          <p className="mt-1 text-sm text-muted">
            Status: <span className="font-semibold">{group.status}</span>
            {isHost && group.status === 'active' ? ' · You are the host' : ''}
          </p>
        </div>
        {isHost && group.status === 'active' ? (
          <Button variant="secondary" loading={closing} onClick={() => void closeGroup()}>
            Close ordering
          </Button>
        ) : null}
      </div>

      {actionError ? <InlineAlert tone="error">{actionError}</InlineAlert> : null}

      {placedResult ? (
        <section
          className="card mt-4 border-emerald-200 bg-emerald-50/40 p-5"
          aria-labelledby="group-placed-heading"
        >
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-success">
              <CheckCircle2 size={22} aria-hidden="true" />
            </span>
            <div>
              <h2 id="group-placed-heading" className="font-display text-xl font-semibold">
                Group order placed
              </h2>
              <p className="mt-1 text-sm text-muted">
                {placedResult.restaurant_name} · {formatInr(placedResult.total_inr)} ·{' '}
                {placedResult.eta_min} min estimated
              </p>
              <p className="mt-1 text-xs text-muted">
                Order ID: <span className="font-mono text-ink">{placedResult.id}</span>
              </p>
              {group.tracking ? (
                <p className="mt-1 text-xs font-medium text-ink">
                  Tracking: {group.tracking.status.replaceAll('_', ' ').toLowerCase()} ·{' '}
                  {group.tracking.eta_minutes_remaining} min remaining
                </p>
              ) : null}
              <div className="mt-3 flex flex-wrap gap-2">
                <Link to={`/orders/${placedResult.id}`} className="btn-primary">
                  Track order
                </Link>
              </div>
            </div>
          </div>
        </section>
      ) : group.status === 'placed' && placedOrderId ? (
        <section className="card mt-4 border-emerald-200 bg-emerald-50/40 p-5">
          <h2 className="font-display text-xl font-semibold">This group order was placed</h2>
          <p className="mt-1 text-xs text-muted">
            Order ID: <span className="font-mono text-ink">{placedOrderId}</span>
          </p>
          {group.tracking ? (
            <p className="mt-2 inline-flex items-center gap-1.5 text-sm font-semibold text-ink">
              <Clock size={15} className="text-berry" aria-hidden="true" />
              {group.tracking.status.replaceAll('_', ' ').toLowerCase()} ·{' '}
              {group.tracking.eta_minutes_remaining} min remaining
            </p>
          ) : null}
          {isHost ? (
            <Link to={`/orders/${placedOrderId}`} className="btn-primary mt-3 inline-flex">
              Track order
            </Link>
          ) : null}
        </section>
      ) : null}

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-4">
          {/* Participants */}
          <div className="card p-4">
            <h2 className="flex items-center gap-2 font-display text-lg font-semibold">
              <Users size={18} className="text-berry" aria-hidden="true" />
              Participants ({group.participants.length})
            </h2>
            <ul className="mt-3 space-y-2">
              {group.participants.map((participant) => {
                const label = participant.label ?? labelFor(group, participant.user_id)
                const isSelf = participant.user_id === profile?.user_id
                const isHostParticipant = participant.user_id === group.host_user_id
                return (
                  <li
                    key={participant.user_id}
                    className="flex items-center gap-3 rounded-lg border border-line bg-white px-3 py-2.5 text-sm"
                  >
                    <ParticipantAvatar label={label} isHost={isHostParticipant} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-semibold">
                        {label}
                        {isSelf ? ' (you)' : ''}
                      </p>
                      <p className="text-[11px] text-muted">
                        {isHostParticipant ? 'Host' : 'Participant'}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider ${
                        isHostParticipant
                          ? 'bg-ivory text-burgundy'
                          : 'bg-cream text-muted'
                      }`}
                    >
                      {participant.role}
                    </span>
                  </li>
                )
              })}
            </ul>
          </div>

          {/* Shared cart */}
          <div className="card p-4">
            <h2 className="font-display text-lg font-semibold">
              Group cart ({group.items.length} items)
            </h2>
            {group.items.length === 0 ? (
              <EmptyState
                title="No items yet"
                message="Participants can add dishes to the shared cart."
              />
            ) : (
              <ul className="mt-3 divide-y divide-line">
                {group.items.map((item) => {
                  const label = item.added_by_label ?? labelFor(group, item.added_by_user_id)
                  const isOwn = item.added_by_user_id === profile?.user_id
                  const canOwnChange = isOwn && group.status === 'active'
                  return (
                    <li key={item.id} className="flex items-start justify-between gap-3 rounded-xl border border-line bg-white p-3 py-3">
                      <div className="flex min-w-0 items-start gap-3">
                        <ParticipantAvatar label={label} isHost={item.added_by_user_id === group.host_user_id} />
                        <div className="min-w-0">
                          <p className="flex flex-wrap items-center gap-1.5 text-sm font-semibold">
                            <span className="rounded-full bg-berry-soft px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wider text-berry">
                              {label}
                            </span>
                            <span>{item.dish_name}</span>
                          </p>
                          <p className="mt-1 text-xs text-muted">
                            {item.qty} × {formatInr(item.unit_price_inr)} ={' '}
                            {formatInr(item.line_total_inr)}
                          </p>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {canOwnChange ? (
                          <QuantityStepper
                            qty={item.qty}
                            itemName={item.dish_name}
                            disabled={itemBusy === item.id}
                            onChange={(qty) => void updateItem(item.id, qty)}
                            onRemove={() => void removeItem(item.id)}
                          />
                        ) : null}
                        {canHostRemove && !canOwnChange ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            aria-label={`Remove ${item.dish_name} added by ${label}`}
                            loading={itemBusy === item.id}
                            onClick={() => void removeItem(item.id)}
                          >
                            <X size={14} aria-hidden="true" />
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          {/* Combined total */}
          <div className="card p-4">
            <div className="flex items-center justify-between text-lg font-bold">
              <span>Total</span>
              <span className="text-berry">{formatInr(group.total_inr)}</span>
            </div>
          </div>

          {/* Menu browsing for participants */}
          {group.restaurant && group.status === 'active' ? (
            <div className="card p-4">
              <h2 className="font-display text-lg font-semibold">
                Menu · {group.restaurant.name}
              </h2>
              <p className="mt-1 text-xs text-muted">
                Dishes are filtered for your diet and declared allergens. The server validates
                every add again.
              </p>
              {menuError ? (
                <div className="mt-3">
                  <InlineAlert tone="error">{menuError}</InlineAlert>
                </div>
              ) : menuLoading && !menu ? (
                <Spinner label="Loading menu" />
              ) : menu ? (
                menu.dishes.length === 0 ? (
                  <EmptyState
                    title="No safe dishes"
                    message="No dishes at this restaurant match your profile."
                  />
                ) : (
                  <ul className="mt-3 divide-y divide-line">
                    {menu.dishes.map((dish) => (
                      <li
                        key={dish.dish_id}
                        className="flex flex-wrap items-center justify-between gap-3 py-3"
                      >
                        <div className="min-w-0">
                          <p className="text-sm font-semibold">{dish.name}</p>
                          <p className="text-xs text-muted">
                            {formatInr(dish.price_inr)} · {dish.kind}
                            {dish.allergen_info === 'unverified'
                              ? ' · allergen data unverified'
                              : ''}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <label htmlFor={`menu-qty-${dish.dish_id}`} className="sr-only">
                            Quantity for {dish.name}
                          </label>
                          <input
                            id={`menu-qty-${dish.dish_id}`}
                            type="number"
                            min={1}
                            max={20}
                            value={menuQty[dish.dish_id] ?? 1}
                            onFocus={(event) => event.currentTarget.select()}
                            onChange={(event) => {
                              const value = Number(event.target.value)
                              if (!Number.isFinite(value)) return
                              setMenuQty((current) => ({
                                ...current,
                                [dish.dish_id]: Math.min(20, Math.max(1, Math.round(value))),
                              }))
                            }}
                            className="input min-h-9 w-16 text-center"
                          />
                          <Button
                            size="sm"
                            loading={itemBusy === dish.dish_id}
                            onClick={() => void addDish(dish.dish_id)}
                          >
                            Add
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )
              ) : null}
            </div>
          ) : null}

          {/* Host final review and placement */}
          {isHost && group.status === 'closed' ? (
            <div className="card p-4">
              <h2 className="font-display text-lg font-semibold">Final review and placement</h2>
              <p className="mt-1 text-sm text-muted">
                Preview locks the exact group items, participant attribution and prices. Nothing is
                placed until you approve and the backend confirms.
              </p>

              {previewError ? (
                <div className="mt-3">
                  <InlineAlert tone="error">{previewError}</InlineAlert>
                </div>
              ) : null}

              {!preview ? (
                <Button
                  className="mt-3"
                  loading={previewLoading}
                  disabled={group.items.length === 0}
                  onClick={() => void previewGroup()}
                >
                  Preview group order
                </Button>
              ) : (
                <div className="mt-3 space-y-3">
                  <div className="rounded-xl border border-line bg-cream p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-muted">
                        Total
                      </span>
                      <span className="font-display text-2xl font-semibold text-berry">
                        {formatInr(preview.total_inr)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-muted">
                      {preview.item_count} items · {preview.participants} participants ·{' '}
                      {preview.eta_min} min estimated
                    </p>
                    <div className="mt-3 border-t border-line pt-3">
                      <p className="label">Exact server summary</p>
                      <p className="whitespace-pre-line text-xs leading-relaxed text-ink">
                        {preview.summary}
                      </p>
                    </div>
                  </div>

                  {preview.warnings.length > 0 ? (
                    <div className="space-y-1.5">
                      {preview.warnings.map((warning) => (
                        <InlineAlert key={warning} tone="warning">
                          <span className="flex items-start gap-1.5">
                            <TriangleAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                            <span>{warning}</span>
                          </span>
                        </InlineAlert>
                      ))}
                    </div>
                  ) : null}

                  {expired ? (
                    <InlineAlert tone="error">
                      This group preview expired. Preview again to see current prices and
                      availability.
                    </InlineAlert>
                  ) : stale ? (
                    <InlineAlert tone="warning">
                      The group order changed after this preview. Preview again before placing.
                    </InlineAlert>
                  ) : (
                    <p className="text-xs font-medium text-muted" role="timer">
                      Confirmation expires in {formatClock(secondsLeft)}
                    </p>
                  )}

                  <label className="flex items-start gap-2.5 rounded-xl border border-line p-3 text-sm font-semibold">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-4 w-4 shrink-0 accent-magenta"
                      checked={approveChecked}
                      onChange={(event) => setApproveChecked(event.target.checked)}
                    />
                    <span>
                      I approve placing this group order for {formatInr(preview.total_inr)}.
                    </span>
                  </label>

                  {preview.requires_high_value_ack ? (
                    <div className="rounded-xl border-2 border-coral/50 bg-rose-50 p-4">
                      <p className="flex items-center gap-1.5 text-sm font-extrabold text-danger">
                        <TriangleAlert size={16} aria-hidden="true" /> High-value group order:{' '}
                        {formatInr(preview.total_inr)}
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-ink/75">
                        This total is above the high-value threshold. Confirm the exact total in
                        this separate acknowledgement.
                      </p>
                      <label className="mt-3 flex items-start gap-2.5 text-sm font-semibold">
                        <input
                          type="checkbox"
                          className="mt-0.5 h-4 w-4 shrink-0 accent-magenta"
                          checked={highValueChecked}
                          onChange={(event) => setHighValueChecked(event.target.checked)}
                        />
                        <span>
                          I separately acknowledge the exact total of{' '}
                          {formatInr(preview.total_inr)} for this high-value group order.
                        </span>
                      </label>
                    </div>
                  ) : null}

                  {placeError ? (
                    <InlineAlert tone="error">
                      {placeError}
                      {existingOrderId ? (
                        <>
                          {' '}
                          <Link
                            to={`/orders/${existingOrderId}`}
                            className="font-bold underline"
                          >
                            Open the placed order
                          </Link>
                        </>
                      ) : null}
                    </InlineAlert>
                  ) : null}

                  <div className="flex flex-wrap gap-2">
                    <Button
                      loading={placing}
                      disabled={
                        expired ||
                        stale ||
                        !approveChecked ||
                        (preview.requires_high_value_ack && !highValueChecked)
                      }
                      onClick={() => void placeGroupOrder()}
                    >
                      {preview.requires_high_value_ack
                        ? 'Place high-value group order'
                        : 'Place group order'}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setPreview(null)
                        setPreviewSignature(null)
                        setPreviewError(null)
                        setPlaceError(null)
                        setApproveChecked(false)
                        setHighValueChecked(false)
                      }}
                    >
                      Close preview
                    </Button>
                  </div>
                  <p className="text-[11px] leading-relaxed text-muted">
                    Placement sends the confirmation id, explicit approval and (when required) the
                    exact acknowledged total to the backend. The backend checks the unchanged group,
                    prices, permissions, diet, allergens and expiry before creating one order.
                  </p>
                </div>
              )}
            </div>
          ) : null}
        </div>

        {/* Sidebar */}
        <div className="space-y-4">
          {isHost ? (
            <div className="card p-4">
              <h3 className="flex items-center gap-2 font-display font-semibold">
                <Link2 size={16} className="text-berry" aria-hidden="true" /> Share invitation
              </h3>
              <p className="mt-1 text-xs text-muted">
                Share this secure link with friends so they can join and add their items.
              </p>
              {invite && link ? (
                <>
                  <label htmlFor="group-invite-link" className="sr-only">
                    Invitation link
                  </label>
                  <input
                    id="group-invite-link"
                    type="text"
                    readOnly
                    value={link}
                    className="input mt-3 text-xs"
                  />
                  {invite.revoked_at ? (
                    <p className="mt-2 text-xs font-semibold text-danger">
                      This link was revoked. Generate a new link to invite more friends.
                    </p>
                  ) : (
                    <p className="mt-2 text-xs text-muted">
                      {invite.expires_at
                        ? `Link expires ${formatDateTime(invite.expires_at)}`
                        : 'This link expires automatically.'}
                    </p>
                  )}
                  <div className="mt-3 grid gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={Boolean(invite.revoked_at)}
                      onClick={() => void copyInviteLink()}
                    >
                      <Copy size={14} aria-hidden="true" /> {copied ? 'Copied!' : 'Copy invite link'}
                    </Button>
                    <div className="grid grid-cols-2 gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={inviteBusy === 'rotate'}
                        onClick={() => void rotateInvite()}
                      >
                        <RefreshCw size={13} aria-hidden="true" /> New link
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        loading={inviteBusy === 'revoke'}
                        disabled={Boolean(invite.revoked_at)}
                        onClick={() => void revokeInvite()}
                      >
                        Revoke link
                      </Button>
                    </div>
                  </div>
                </>
              ) : (
                <p className="mt-3 text-xs text-muted">Invitation link is not available yet.</p>
              )}
            </div>
          ) : null}

          {group.restaurant ? (
            <div className="card p-4">
              <h3 className="font-display font-semibold">Restaurant</h3>
              <p className="mt-2 text-sm font-semibold">{group.restaurant.name}</p>
              <p className="text-xs text-muted">
                {group.restaurant.city} · {group.restaurant.is_open ? 'Open now' : 'Closed'}
              </p>
              <p className="mt-2 text-xs text-muted">
                Everyone contributes to the same restaurant. The combined order is placed once by
                the host.
              </p>
            </div>
          ) : null}

          <div className="card p-4">
            <h3 className="font-display font-semibold">Permissions</h3>
            <ul className="mt-2 space-y-1 text-xs text-muted">
              <li>• Only the host can close, preview and place</li>
              <li>• Participants add and update their own items</li>
              <li>• The host can remove unwanted items</li>
              <li>• Safety rules always apply to every participant</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  )
}
