import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ReceiptText } from 'lucide-react'
import { apiUrl, ordersApi, userFacingError } from '../lib/api'
import { ORDER_STATUS_LABEL, ORDER_STATUS_STEPS } from '../lib/format'
import type { Order, OrderStatus, OrderUpdateEvent } from '../types/api'
import { OrderStatusBadge } from './OrderStatusBadge'

const TERMINAL: OrderStatus[] = ['DELIVERED', 'CANCELLED']

export function ActiveOrderTracker({ refreshKey }: { refreshKey: number }) {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [liveOrder, setLiveOrder] = useState<Order | null>(null)
  const [retryKey, setRetryKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    ordersApi
      .list(controller.signal)
      .then((response) => {
        setOrders(response)
        setLoading(false)
      })
      .catch((caught) => {
        if (caught instanceof DOMException && caught.name === 'AbortError') return
        setError(userFacingError(caught))
        setLoading(false)
      })
    return () => controller.abort()
  }, [refreshKey, retryKey])

  useEffect(() => {
    if (!orders) {
      setLiveOrder(null)
      return
    }
    const active = orders.find((order) => !TERMINAL.includes(order.status))
    setLiveOrder(active ?? orders[0] ?? null)
  }, [orders])

  const liveTerminal = liveOrder ? TERMINAL.includes(liveOrder.status) : true

  useEffect(() => {
    if (!liveOrder || liveTerminal) return
    const orderId = liveOrder.id
    const source = new EventSource(apiUrl(`/api/orders/${encodeURIComponent(orderId)}/stream`), {
      withCredentials: true,
    })
    const onUpdate = (event: MessageEvent<string>) => {
      try {
        const update = JSON.parse(event.data) as OrderUpdateEvent
        setLiveOrder((current) =>
          current && current.id === orderId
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
        if (TERMINAL.includes(update.status)) source.close()
      } catch {
        // Keep the last confirmed status when a frame cannot be parsed.
      }
    }
    source.addEventListener('order_update', onUpdate as EventListener)
    return () => {
      source.removeEventListener('order_update', onUpdate as EventListener)
      source.close()
    }
  }, [liveOrder, liveTerminal])

  return (
    <section className="card p-4" aria-labelledby="mini-tracker-heading">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ReceiptText size={16} className="text-berry" aria-hidden="true" />
          <h2 id="mini-tracker-heading" className="font-display text-lg font-semibold">
            Order tracker
          </h2>
        </div>
        {liveOrder ? <OrderStatusBadge status={liveOrder.status} /> : null}
      </div>

      {loading && !orders ? (
        <div className="mt-3 space-y-2" aria-busy="true">
          <div className="skeleton h-4 w-2/3" />
          <div className="skeleton h-4 w-1/2" />
        </div>
      ) : error ? (
        <p className="mt-2 text-xs text-muted">
          {error}{' '}
          <button
            type="button"
            className="font-bold text-berry underline"
            onClick={() => setRetryKey((value) => value + 1)}
          >
            Retry
          </button>
        </p>
      ) : !liveOrder ? (
        <p className="mt-2 text-xs leading-relaxed text-muted">
          No orders yet. When you place an order, its live status appears here.
        </p>
      ) : (
        <>
          <p className="mt-2 text-xs font-medium text-muted">
            {liveOrder.restaurant_name}
            {!TERMINAL.includes(liveOrder.status)
              ? ` · ${liveOrder.eta_minutes_remaining} min remaining`
              : ''}
          </p>
          {liveOrder.status !== 'CANCELLED' ? (
            <ol className="mt-3 flex flex-wrap gap-1" aria-label="Live order status steps">
              {ORDER_STATUS_STEPS.map((status, index) => {
                const currentIndex = ORDER_STATUS_STEPS.indexOf(liveOrder.status)
                const reached = currentIndex >= 0 && index <= currentIndex
                const current = status === liveOrder.status
                return (
                  <li
                    key={status}
                    className={`rounded px-1.5 py-1 text-[9px] font-extrabold uppercase tracking-wide ${
                      current
                        ? 'bg-magenta text-white'
                        : reached
                          ? 'bg-emerald-50 text-success'
                          : 'bg-cream text-muted'
                    }`}
                  >
                    {ORDER_STATUS_LABEL[status]}
                  </li>
                )
              })}
            </ol>
          ) : (
            <p className="mt-2 text-xs font-medium text-danger">Order cancelled.</p>
          )}
          <Link
            to={`/orders/${liveOrder.id}`}
            className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-berry hover:underline"
          >
            {TERMINAL.includes(liveOrder.status) ? 'View order' : 'Track order'}{' '}
            <ArrowRight size={12} aria-hidden="true" />
          </Link>
        </>
      )}
    </section>
  )
}
