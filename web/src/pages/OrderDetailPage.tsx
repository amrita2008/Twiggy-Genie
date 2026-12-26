import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  MapPin,
  Radio,
  ReceiptText,
  TriangleAlert,
  XCircle,
} from 'lucide-react'
import { ApiError, apiUrl, ordersApi, userFacingError } from '../lib/api'
import {
  ORDER_STATUS_LABEL,
  ORDER_STATUS_STEPS,
  formatDateTime,
  formatInr,
  formatTime,
} from '../lib/format'
import type { Order, OrderStatus, OrderUpdateEvent } from '../types/api'
import { Button } from '../components/Button'
import { Dialog } from '../components/Dialog'
import { OrderStatusBadge } from '../components/OrderStatusBadge'
import { EmptyState, ErrorState, InlineAlert } from '../components/States'

const CANCELLABLE: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING']
const TERMINAL: OrderStatus[] = ['DELIVERED', 'CANCELLED']

const CANCEL_ERROR_COPY: Record<string, string> = {
  ORDER_NOT_CANCELLABLE: 'This order can no longer be cancelled.',
  NOT_FOUND: 'This order was not found.',
  NETWORK: 'Could not reach the server. Check your connection and try again.',
}

export function OrderDetailPage() {
  const { orderId = '' } = useParams()
  const [order, setOrder] = useState<Order | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notFound, setNotFound] = useState(false)
  const [retryKey, setRetryKey] = useState(0)
  const [livePaused, setLivePaused] = useState(false)
  const [liveError, setLiveError] = useState<string | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [cancelling, setCancelling] = useState(false)
  const [cancelError, setCancelError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    setNotFound(false)
    ordersApi
      .get(orderId, controller.signal)
      .then((response) => {
        setOrder(response)
        setLoading(false)
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        if (caught instanceof ApiError && caught.code === 'NOT_FOUND') setNotFound(true)
        else setError(userFacingError(caught))
        setLoading(false)
      })
    return () => controller.abort()
  }, [orderId, retryKey])

  const hasOrder = order !== null
  const terminal = order ? TERMINAL.includes(order.status) : false

  useEffect(() => {
    if (!hasOrder || terminal) return
    const source = new EventSource(apiUrl(`/api/orders/${encodeURIComponent(orderId)}/stream`), {
      withCredentials: true,
    })
    source.onopen = () => {
      setLivePaused(false)
      setLiveError(null)
    }
    const onUpdate = (event: MessageEvent<string>) => {
      try {
        const update = JSON.parse(event.data) as OrderUpdateEvent
        setOrder((current) =>
          current
            ? {
                ...current,
                status: update.status,
                eta_min: update.eta_min,
                eta_minutes_remaining: update.eta_minutes_remaining,
                restaurant_name: update.restaurant_name,
                history: update.history,
              }
            : current,
        )
        setLivePaused(false)
        setLiveError(null)
        if (TERMINAL.includes(update.status)) source.close()
      } catch {
        setLiveError('The live update could not be read.')
      }
    }
    const onError = (event: Event) => {
      if (event instanceof MessageEvent) {
        try {
          const body = JSON.parse(event.data) as { message?: string }
          setLiveError(body.message ?? 'Live updates stopped.')
        } catch {
          setLiveError('Live updates stopped.')
        }
        setLivePaused(true)
      } else {
        setLivePaused(true)
      }
    }
    source.addEventListener('order_update', onUpdate as EventListener)
    source.addEventListener('error', onError)
    return () => {
      source.removeEventListener('order_update', onUpdate as EventListener)
      source.removeEventListener('error', onError)
      source.close()
    }
  }, [orderId, terminal, hasOrder])

  async function cancelOrder() {
    if (!order) return
    setCancelling(true)
    setCancelError(null)
    try {
      const updated = await ordersApi.cancel(order.id)
      setOrder(updated)
      setConfirmCancel(false)
    } catch (caught) {
      if (caught instanceof ApiError) {
        setCancelError(CANCEL_ERROR_COPY[caught.code] ?? userFacingError(caught))
      } else {
        setCancelError(userFacingError(caught))
      }
      setConfirmCancel(false)
    } finally {
      setCancelling(false)
    }
  }

  if (loading && !order) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6" aria-busy="true">
        <div className="skeleton h-4 w-28" />
        <div className="card mt-4 space-y-3 p-6">
          <div className="skeleton h-8 w-1/2" />
          <div className="skeleton h-4 w-1/3" />
          <div className="skeleton h-24 w-full" />
        </div>
      </div>
    )
  }

  if (notFound) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <EmptyState
          icon={<ReceiptText size={22} aria-hidden="true" />}
          title="Order not found"
          message="This order does not exist or belongs to another account."
          action={
            <Link to="/orders" className="btn-primary">
              Back to orders
            </Link>
          }
        />
      </div>
    )
  }

  if (error || !order) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12 sm:px-6">
        <ErrorState
          message={error ?? 'Could not load this order.'}
          onRetry={() => setRetryKey((value) => value + 1)}
        />
      </div>
    )
  }

  const currentStep = ORDER_STATUS_STEPS.indexOf(order.status)
  const historyByStatus = new Map(order.history.map((event) => [event.status, event.at]))
  const canCancel = CANCELLABLE.includes(order.status)
  const active = !TERMINAL.includes(order.status)

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
      <Link to="/orders" className="inline-flex items-center gap-1.5 text-sm font-bold text-berry hover:underline">
        <ArrowLeft size={15} aria-hidden="true" /> Back to orders
      </Link>

      <section className="card mt-3 overflow-hidden">
        <div className="border-b border-line bg-cream/70 p-5 sm:p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <p className="section-eyebrow">Order tracking</p>
                <OrderStatusBadge status={order.status} />
              </div>
              <h1 className="mt-2 font-display text-3xl font-semibold">
                {order.restaurant_name}
              </h1>
              <p className="mt-1 text-sm text-muted">
                {formatInr(order.total_inr)} · placed {formatDateTime(order.placed_at)}
              </p>
              <p className="mt-1 break-all text-xs text-muted">
                Order ID: <span className="font-mono text-ink">{order.id}</span>
              </p>
            </div>
            <div className="flex flex-col items-start gap-2 sm:items-end">
              {active ? (
                <div className="text-left sm:text-right">
                  <p className="font-display text-2xl font-semibold text-berry">
                    {order.eta_minutes_remaining} min
                  </p>
                  <p className="text-xs text-muted">estimated remaining · {order.eta_min} min total</p>
                </div>
              ) : null}
              {canCancel ? (
                <Button variant="secondary" size="sm" onClick={() => setConfirmCancel(true)}>
                  <XCircle size={14} aria-hidden="true" /> Cancel order
                </Button>
              ) : null}
            </div>
          </div>
          {active ? (
            <p className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-muted">
              <Radio size={13} className={livePaused ? 'text-warning' : 'text-success'} aria-hidden="true" />
              {livePaused
                ? 'Live updates are paused. Reconnecting…'
                : 'Live updates are on. Status comes from the order stream.'}
            </p>
          ) : null}
        </div>

        <div className="p-5 sm:p-6">
          {cancelError ? (
            <div className="mb-4">
              <InlineAlert tone="error">{cancelError}</InlineAlert>
            </div>
          ) : null}
          {liveError && active ? (
            <div className="mb-4">
              <InlineAlert tone="warning">{liveError} You can refresh the page for the latest status.</InlineAlert>
            </div>
          ) : null}
          {order.status === 'CANCELLED' ? (
            <div className="mb-4">
              <InlineAlert tone="info">
                This order was cancelled. No further delivery updates will be sent.
              </InlineAlert>
            </div>
          ) : null}

          {order.status !== 'CANCELLED' ? (
            <div>
              <h2 className="font-display text-xl font-semibold">Progress</h2>
              <ol className="mt-4 grid gap-2 sm:grid-cols-5" aria-label="Order progress">
                {ORDER_STATUS_STEPS.map((status, index) => {
                  const reached = currentStep >= 0 && index <= currentStep
                  const current = status === order.status
                  const timestamp = historyByStatus.get(status)
                  return (
                    <li
                      key={status}
                      className={`rounded-xl border p-3 ${
                        current
                          ? 'border-magenta bg-berry-soft/80 text-berry'
                          : reached
                            ? 'border-emerald-200 bg-emerald-50/60 text-success'
                            : 'border-line bg-white text-muted'
                      }`}
                    >
                      <span className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wide">
                        {reached ? <CheckCircle2 size={13} aria-hidden="true" /> : null}
                        {ORDER_STATUS_LABEL[status]}
                      </span>
                      <span className="mt-1 block text-[11px] font-medium text-muted">
                        {timestamp ? formatTime(timestamp) : current ? 'In progress' : 'Pending'}
                      </span>
                    </li>
                  )
                })}
              </ol>
            </div>
          ) : null}

          <div className="mt-7 grid gap-6 md:grid-cols-[1.2fr_0.8fr]">
            <div>
              <h2 className="font-display text-xl font-semibold">Items</h2>
              <ul className="mt-3 divide-y divide-line rounded-xl border border-line">
                {order.items.map((item) => (
                  <li key={item.dish_id} className="flex items-start justify-between gap-3 p-3">
                    <div>
                      <p className="text-sm font-semibold">{item.name}</p>
                      <p className="mt-0.5 text-xs text-muted">
                        {item.qty} × {formatInr(item.unit_price_inr)}
                      </p>
                    </div>
                    <span className="text-sm font-extrabold">{formatInr(item.line_total_inr)}</span>
                  </li>
                ))}
                <li className="flex items-center justify-between gap-3 bg-cream/70 p-3 font-bold">
                  <span>Total</span>
                  <span>{formatInr(order.total_inr)}</span>
                </li>
              </ul>

              <h2 className="mt-6 font-display text-xl font-semibold">Delivery details</h2>
              <dl className="mt-3 space-y-3 rounded-xl border border-line p-4 text-sm">
                <div>
                  <dt className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-muted">
                    <MapPin size={15} className="shrink-0 text-berry" aria-hidden="true" /> Address
                  </dt>
                  <dd className="mt-1">{order.delivery_address}</dd>
                </div>
                <div>
                  <dt className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-muted">
                    <Clock size={15} className="shrink-0 text-berry" aria-hidden="true" /> Placed at
                  </dt>
                  <dd className="mt-1">{formatDateTime(order.placed_at)}</dd>
                </div>
                {order.cancelled_at ? (
                  <div className="text-danger">
                    <dt className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
                      <TriangleAlert size={15} className="shrink-0" aria-hidden="true" /> Cancelled at
                    </dt>
                    <dd className="mt-1">{formatDateTime(order.cancelled_at)}</dd>
                  </div>
                ) : null}
              </dl>
            </div>

            <div>
              <h2 className="font-display text-xl font-semibold">Status history</h2>
              <ol className="mt-3 space-y-0 border-l-2 border-line pl-4">
                {order.history.map((event, index) => (
                  <li key={`${event.status}-${event.at}`} className="relative pb-4 last:pb-0">
                    <span
                      className={`absolute -left-[1.32rem] top-1 h-2.5 w-2.5 rounded-full ${
                        index === order.history.length - 1 ? 'bg-magenta' : 'bg-berry/30'
                      }`}
                      aria-hidden="true"
                    />
                    <p className="text-sm font-bold">
                      {ORDER_STATUS_LABEL[event.status] ?? event.status}
                    </p>
                    <p className="text-xs text-muted">{formatDateTime(event.at)}</p>
                  </li>
                ))}
              </ol>
              <p className="mt-3 text-[11px] leading-relaxed text-muted">
                History comes from recorded order events. Cancellation is possible only before the
                order goes out for delivery.
              </p>
            </div>
          </div>
        </div>
      </section>

      <Dialog
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title="Cancel this order?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmCancel(false)}>
              Keep order
            </Button>
            <Button variant="danger" loading={cancelling} onClick={() => void cancelOrder()}>
              Yes, cancel order
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted">
          This cancels your order from <strong className="text-ink">{order.restaurant_name}</strong>{' '}
          ({formatInr(order.total_inr)}). This action cannot be undone.
        </p>
      </Dialog>
    </div>
  )
}
