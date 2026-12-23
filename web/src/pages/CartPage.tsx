import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle2, ChevronLeft, Clock, MapPin, ReceiptText, TriangleAlert } from 'lucide-react'
import { useCart } from '../context/CartContext'
import { ApiError, ordersApi, userFacingError } from '../lib/api'
import { formatClock, formatInr } from '../lib/format'
import type { Order, PreviewResponse } from '../types/api'
import { Button } from '../components/Button'
import { CartPanel } from '../components/CartPanel'
import { InlineAlert } from '../components/States'

const PLACE_ERROR_COPY: Record<string, string> = {
  HIGH_VALUE_ACK_REQUIRED: 'Tick the high-value acknowledgement before placing this order.',
  CONFIRMATION_EXPIRED: 'This order preview expired. Create a new preview to continue.',
  CONFIRMATION_CART_CHANGED: 'Your cart changed after the preview. Create a new preview.',
  CONFIRMATION_USED: 'This confirmation was already used. Check your orders for the result.',
  CONFIRMATION_NOT_FOUND: 'This confirmation is no longer available. Create a new preview.',
  RESTAURANT_CLOSED: 'The restaurant is closed right now, so the order cannot be placed.',
  ORDER_NOT_CANCELLABLE: 'This order can no longer be cancelled.',
}

export function CartPage() {
  const { cart, revision, refresh } = useCart()
  const [preview, setPreview] = useState<PreviewResponse | null>(null)
  const [previewForRevision, setPreviewForRevision] = useState<number | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [placing, setPlacing] = useState(false)
  const [placeError, setPlaceError] = useState<string | null>(null)
  const [highValueAck, setHighValueAck] = useState(false)
  const [now, setNow] = useState(() => Date.now())
  const [placedOrder, setPlacedOrder] = useState<Order | null>(null)
  const [usedOrderId, setUsedOrderId] = useState<string | null>(null)

  useEffect(() => {
    if (!preview) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [preview])

  const expiresAtMs = preview ? new Date(preview.expires_at).getTime() : 0
  const secondsLeft = preview ? Math.max(0, Math.floor((expiresAtMs - now) / 1000)) : 0
  const expired = Boolean(preview) && secondsLeft <= 0
  const stale = preview !== null && previewForRevision !== revision

  async function createPreview() {
    setPreviewLoading(true)
    setPreviewError(null)
    setPlaceError(null)
    setHighValueAck(false)
    setUsedOrderId(null)
    try {
      const response = await ordersApi.preview()
      setPreview(response)
      setPreviewForRevision(revision)
      setNow(Date.now())
    } catch (error) {
      if (error instanceof ApiError && error.code === 'CART_EMPTY') {
        setPreviewError('Your cart is empty. Add something before ordering.')
      } else {
        setPreviewError(userFacingError(error))
      }
      setPreview(null)
    } finally {
      setPreviewLoading(false)
    }
  }

  async function placeOrder() {
    if (!preview || expired || stale) return
    setPlacing(true)
    setPlaceError(null)
    setUsedOrderId(null)
    try {
      const order = await ordersApi.place(
        preview.confirmation_id,
        preview.requires_high_value_ack ? highValueAck : false,
      )
      setPlacedOrder(order)
      setPreview(null)
      await refresh()
    } catch (error) {
      if (error instanceof ApiError) {
        const message = PLACE_ERROR_COPY[error.code] ?? userFacingError(error)
        setPlaceError(message)
        if (error.code === 'CONFIRMATION_USED') {
          const existing = error.details.existing_order_id
          if (typeof existing === 'string') setUsedOrderId(existing)
        }
        if (error.code === 'CONFIRMATION_EXPIRED' || error.code === 'CONFIRMATION_CART_CHANGED') {
          setPreviewForRevision(-1)
        }
      } else {
        setPlaceError(userFacingError(error))
      }
    } finally {
      setPlacing(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
      <Link to="/explore" className="inline-flex items-center gap-1.5 text-sm font-bold text-berry hover:underline">
        <ChevronLeft size={15} aria-hidden="true" /> Keep exploring
      </Link>
      <div className="mt-2">
        <p className="section-eyebrow">Cart</p>
        <h1 className="mt-1 text-3xl font-semibold sm:text-4xl">Your order, checked twice</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted">
          Update quantities here. When you review your cart, the server locks in the exact items,
          prices and total. Nothing is placed until you confirm.
        </p>
      </div>

      {placedOrder ? (
        <section className="card mt-6 border-emerald-200 bg-emerald-50/40 p-6" aria-labelledby="placed-heading">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div className="flex items-start gap-3">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-success">
                <CheckCircle2 size={24} aria-hidden="true" />
              </span>
              <div>
                <h2 id="placed-heading" className="font-display text-2xl font-semibold">
                  Order placed
                </h2>
                <p className="mt-1 text-sm text-muted">
                  {placedOrder.restaurant_name} · {formatInr(placedOrder.total_inr)} ·{' '}
                  {placedOrder.eta_min} min estimated
                </p>
                <p className="mt-1 text-xs text-muted">
                  Order ID: <span className="font-mono text-ink">{placedOrder.id}</span>
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link to={`/orders/${placedOrder.id}`} className="btn-primary">
                Track order
              </Link>
              <Link to="/explore" className="btn-secondary">
                Order something else
              </Link>
            </div>
          </div>
        </section>
      ) : null}

      <div className="mt-5 grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <section aria-label="Cart items">
          <CartPanel />
        </section>

        <aside className="card h-fit p-5 lg:sticky lg:top-36" aria-label="Order review and approval">
          <div className="flex items-center gap-2">
            <ReceiptText size={18} className="text-berry" aria-hidden="true" />
            <h2 className="font-display text-xl font-semibold">Review and approve</h2>
          </div>

          {!preview ? (
            <>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                The server will re-check restaurant hours, your diet, declared allergens and current
                prices, then create a short-lived confirmation.
              </p>
              {previewError ? (
                <div className="mt-3">
                  <InlineAlert tone="error">{previewError}</InlineAlert>
                </div>
              ) : null}
              <Button
                className="mt-4 w-full"
                loading={previewLoading}
                disabled={!cart || cart.items.length === 0}
                onClick={() => void createPreview()}
              >
                Review order
              </Button>
              {cart && cart.items.length === 0 ? (
                <p className="mt-2 text-xs text-muted">Add a dish to review an order.</p>
              ) : null}
            </>
          ) : (
            <>
              <div className="mt-3 rounded-xl border border-line bg-cream p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-muted">Total</span>
                  <span className="font-display text-2xl font-semibold text-berry">
                    {formatInr(preview.total_inr)}
                  </span>
                </div>
                <div className="mt-3 grid gap-1.5 text-xs text-muted">
                  <span className="inline-flex items-center gap-1.5">
                    <Clock size={13} aria-hidden="true" /> {preview.eta_min} min estimated delivery
                  </span>
                  <span className="inline-flex items-start gap-1.5">
                    <MapPin size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
                    <span>{preview.delivery_address}</span>
                  </span>
                </div>
                <div className="mt-3 border-t border-line pt-3">
                  <p className="label">Exact server summary</p>
                  <p className="whitespace-pre-line text-xs leading-relaxed text-ink">
                    {preview.summary}
                  </p>
                </div>
              </div>

              {preview.warnings.length > 0 ? (
                <div className="mt-3 space-y-1.5">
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
                <div className="mt-3">
                  <InlineAlert tone="error">
                    This preview expired. Create a new preview to see the current price and availability.
                  </InlineAlert>
                </div>
              ) : stale ? (
                <div className="mt-3">
                  <InlineAlert tone="warning">
                    Your cart changed after this preview. Create a new preview before placing the order.
                  </InlineAlert>
                </div>
              ) : (
                <p className="mt-2 text-xs font-medium text-muted" role="timer">
                  Confirmation expires in {formatClock(secondsLeft)}
                </p>
              )}

              {preview.requires_high_value_ack ? (
                <div className="mt-3 rounded-xl border-2 border-coral/50 bg-rose-50 p-4">
                  <p className="flex items-center gap-1.5 text-sm font-extrabold text-danger">
                    <TriangleAlert size={16} aria-hidden="true" /> High-value order: {formatInr(preview.total_inr)}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-ink/75">
                    This total is above the high-value threshold. Confirm that you understand the full
                    total before placing the order.
                  </p>
                  <label className="mt-3 flex items-start gap-2.5 text-sm font-semibold">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-4 w-4 shrink-0 accent-magenta"
                      checked={highValueAck}
                      onChange={(event) => setHighValueAck(event.target.checked)}
                    />
                    <span>
                      I understand the total is {formatInr(preview.total_inr)} and I confirm this
                      high-value order.
                    </span>
                  </label>
                </div>
              ) : null}

              {placeError ? (
                <div className="mt-3">
                  <InlineAlert tone="error">
                    {placeError}
                    {usedOrderId ? (
                      <>
                        {' '}
                        <Link to={`/orders/${usedOrderId}`} className="font-bold underline">
                          Open the placed order
                        </Link>
                      </>
                    ) : null}
                  </InlineAlert>
                </div>
              ) : null}

              <div className="mt-4 space-y-2">
                <Button
                  className="w-full"
                  loading={placing}
                  disabled={
                    expired ||
                    stale ||
                    (preview.requires_high_value_ack && !highValueAck)
                  }
                  onClick={() => void placeOrder()}
                >
                  {preview.requires_high_value_ack ? 'Place high-value order' : 'Place order'}
                </Button>
                <Button
                  variant="secondary"
                  className="w-full"
                  onClick={() => {
                    setPreview(null)
                    setPreviewError(null)
                    setPlaceError(null)
                  }}
                >
                  Close preview
                </Button>
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-muted">
                Placing the order sends the exact confirmation id to the backend. The backend checks
                that the cart is unchanged, the confirmation is unused and unexpired, and any
                high-value acknowledgement is present.
              </p>
            </>
          )}
        </aside>
      </div>
    </div>
  )
}
