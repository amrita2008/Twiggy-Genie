import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Clock, MapPin, ShoppingBag, Store, Trash2, TriangleAlert } from 'lucide-react'
import { useCart } from '../context/CartContext'
import { cartErrorCopy } from '../lib/cartErrors'
import { formatInr } from '../lib/format'
import { Button } from './Button'
import { Dialog } from './Dialog'
import { QuantityStepper } from './QuantityStepper'
import { EmptyState, ErrorState, InlineAlert } from './States'

export function CartPanel({ onNavigate }: { onNavigate?: () => void }) {
  const { cart, loading, error, refresh, setQty, removeItem, clear } = useCart()
  const [busyDish, setBusyDish] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [confirmClear, setConfirmClear] = useState(false)
  const [clearing, setClearing] = useState(false)

  if (loading && !cart) {
    return (
      <div className="space-y-3" aria-busy="true">
        <div className="skeleton h-16 w-full" />
        <div className="skeleton h-20 w-full" />
        <div className="skeleton h-28 w-full" />
      </div>
    )
  }
  if (error && !cart) {
    return <ErrorState message={error} onRetry={() => void refresh()} />
  }
  if (!cart || cart.items.length === 0) {
    return (
      <EmptyState
        icon={<ShoppingBag size={20} aria-hidden="true" />}
        title="Your cart is empty"
        message="Add a dish you like, or ask Genie to find something for your mood and budget."
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Link to="/explore" className="btn-primary" onClick={onNavigate}>
              Explore food
            </Link>
            <Link to="/genie" className="btn-secondary" onClick={onNavigate}>
              Ask Genie
            </Link>
          </div>
        }
      />
    )
  }

  async function changeQty(dishId: string, qty: number) {
    setBusyDish(dishId)
    setActionError(null)
    try {
      if (qty <= 0) await removeItem(dishId)
      else await setQty(dishId, qty)
    } catch (caught) {
      setActionError(cartErrorCopy(caught))
    } finally {
      setBusyDish(null)
    }
  }

  async function remove(dishId: string) {
    setBusyDish(dishId)
    setActionError(null)
    try {
      await removeItem(dishId)
    } catch (caught) {
      setActionError(cartErrorCopy(caught))
    } finally {
      setBusyDish(null)
    }
  }

  async function confirmClearCart() {
    setClearing(true)
    setActionError(null)
    try {
      await clear()
      setConfirmClear(false)
    } catch (caught) {
      setActionError(cartErrorCopy(caught))
    } finally {
      setClearing(false)
    }
  }

  const overBy = cart.subtotal_inr - cart.budget_inr

  return (
    <div className="space-y-4">
      {actionError ? <InlineAlert tone="error">{actionError}</InlineAlert> : null}
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Store size={16} className="shrink-0 text-berry" aria-hidden="true" />
          <span className="truncate text-sm font-bold">
            {cart.restaurant?.name ?? 'Your cart'}
          </span>
          {cart.restaurant ? (
            <span
              className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                cart.restaurant.is_open ? 'bg-emerald-50 text-success' : 'bg-rose-50 text-danger'
              }`}
            >
              {cart.restaurant.is_open ? 'Open' : 'Closed'}
            </span>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => setConfirmClear(true)}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold text-muted hover:bg-rose-50 hover:text-danger"
        >
          <Trash2 size={13} aria-hidden="true" /> Clear
        </button>
      </div>

      {cart.restaurant && !cart.restaurant.is_open ? (
        <InlineAlert tone="warning">This restaurant is closed now. It must be open to place an order.</InlineAlert>
      ) : null}

      <ul className="divide-y divide-line/80 rounded-xl border border-line bg-white">
        {cart.items.map((item) => (
          <li key={item.dish_id} className="flex items-start justify-between gap-3 p-3">
            <div className="min-w-0">
              <p className="text-sm font-semibold leading-snug">{item.name}</p>
              <p className="mt-0.5 text-xs text-muted">
                {formatInr(item.unit_price_inr)} each · {formatInr(item.line_total_inr)}
              </p>
              <div className="mt-2">
                <QuantityStepper
                  qty={item.qty}
                  itemName={item.name}
                  disabled={busyDish === item.dish_id}
                  onChange={(qty) => void changeQty(item.dish_id, qty)}
                  onRemove={() => void remove(item.dish_id)}
                />
              </div>
            </div>
            <span className="shrink-0 text-sm font-extrabold text-ink">
              {formatInr(item.line_total_inr)}
            </span>
          </li>
        ))}
      </ul>

      <div className="space-y-2 rounded-xl bg-cream p-3.5 text-sm">
        <div className="flex items-center justify-between font-bold">
          <span>Subtotal</span>
          <span>{formatInr(cart.subtotal_inr)}</span>
        </div>
        <div className="flex items-center justify-between text-xs text-muted">
          <span className="inline-flex items-center gap-1">
            <Clock size={13} aria-hidden="true" /> Estimated delivery
          </span>
          <span className="font-semibold text-ink">{cart.eta_min} min</span>
        </div>
        <div className="flex items-start justify-between gap-3 text-xs text-muted">
          <span className="inline-flex items-center gap-1">
            <MapPin size={13} className="mt-0.5" aria-hidden="true" /> Deliver to
          </span>
          <span className="max-w-[65%] text-right font-medium text-ink">{cart.delivery_address}</span>
        </div>
        <div className="flex items-center justify-between text-xs text-muted">
          <span>Your budget</span>
          <span className="font-semibold text-ink">{formatInr(cart.budget_inr)}</span>
        </div>
      </div>

      {cart.over_budget ? (
        <InlineAlert tone="warning">
          <span className="flex items-start gap-1.5">
            <TriangleAlert size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>
              This cart is {formatInr(Math.max(overBy, 0))} over your budget of{' '}
              {formatInr(cart.budget_inr)}. You can still order, or adjust quantities.
            </span>
          </span>
        </InlineAlert>
      ) : null}
      {cart.high_value ? (
        <InlineAlert tone="warning">
          <span className="flex items-start gap-1.5">
            <TriangleAlert size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>
              This is a high-value order. It needs two separate confirmations: your approval and a
              second acknowledgement of the total.
            </span>
          </span>
        </InlineAlert>
      ) : null}

      {onNavigate ? (
        <Link to="/cart" onClick={onNavigate} className="btn-primary w-full">
          Open cart <ArrowRight size={15} aria-hidden="true" />
        </Link>
      ) : null}

      <Dialog
        open={confirmClear}
        onClose={() => setConfirmClear(false)}
        title="Clear your cart?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmClear(false)}>
              Keep cart
            </Button>
            <Button variant="danger" loading={clearing} onClick={() => void confirmClearCart()}>
              Clear cart
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted">
          This removes every item from your cart. Any order preview will also stop working.
        </p>
      </Dialog>
    </div>
  )
}
