import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Clock, RefreshCw, ReceiptText } from 'lucide-react'
import { ordersApi, userFacingError } from '../lib/api'
import { formatDateTime, formatInr } from '../lib/format'
import type { Order } from '../types/api'
import { Button } from '../components/Button'
import { OrderStatusBadge } from '../components/OrderStatusBadge'
import { EmptyState, ErrorState } from '../components/States'

export function OrdersPage() {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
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
  }, [retryKey])

  return (
    <div className="mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="section-eyebrow">Orders</p>
          <h1 className="mt-1 text-3xl font-semibold sm:text-4xl">Your order history</h1>
          <p className="mt-2 text-sm text-muted">Track live status and review past orders.</p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          loading={loading && orders !== null}
          onClick={() => setRetryKey((value) => value + 1)}
        >
          <RefreshCw size={14} aria-hidden="true" /> Refresh
        </Button>
      </div>

      <div className="mt-6">
        {loading && !orders ? (
          <div className="space-y-4" aria-busy="true">
            {[0, 1, 2].map((key) => (
              <div key={key} className="card space-y-3 p-5">
                <div className="skeleton h-5 w-1/3" />
                <div className="skeleton h-3 w-1/2" />
                <div className="skeleton h-3 w-2/3" />
              </div>
            ))}
          </div>
        ) : error ? (
          <ErrorState message={error} onRetry={() => setRetryKey((value) => value + 1)} />
        ) : orders && orders.length === 0 ? (
          <EmptyState
            icon={<ReceiptText size={22} aria-hidden="true" />}
            title="No orders yet"
            message="When you place an order from your cart or through Genie, it will appear here with live tracking."
            action={
              <Link to="/explore" className="btn-primary">
                Explore food
              </Link>
            }
          />
        ) : orders ? (
          <ul className="space-y-4">
            {orders.map((order) => {
              const itemCount = order.items.reduce((sum, item) => sum + item.qty, 0)
              const active = order.status !== 'DELIVERED' && order.status !== 'CANCELLED'
              return (
                <li key={order.id} className="card p-5 transition hover:border-berry/25">
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="font-display text-xl font-semibold">
                          {order.restaurant_name}
                        </h2>
                        <OrderStatusBadge status={order.status} />
                      </div>
                      <p className="mt-1 text-sm text-muted">
                        {formatInr(order.total_inr)} · {itemCount}{' '}
                        {itemCount === 1 ? 'item' : 'items'} · {formatDateTime(order.placed_at)}
                      </p>
                      <p className="mt-1 truncate text-xs text-muted">
                        {order.items.map((item) => `${item.qty} × ${item.name}`).join(', ')}
                      </p>
                      <p className="mt-1 text-xs text-muted">
                        Order ID: <span className="font-mono">{order.id.slice(0, 8)}</span>
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col items-start gap-2 sm:items-end">
                      {active ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-berry">
                          <Clock size={13} aria-hidden="true" /> {order.eta_minutes_remaining} min
                          remaining
                        </span>
                      ) : null}
                      <Link to={`/orders/${order.id}`} className="btn-secondary btn-sm">
                        {active ? 'Track order' : 'View details'}{' '}
                        <ArrowRight size={13} aria-hidden="true" />
                      </Link>
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        ) : null}
      </div>
    </div>
  )
}
