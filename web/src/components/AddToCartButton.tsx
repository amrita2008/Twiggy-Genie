import { useState } from 'react'
import { Check, Plus } from 'lucide-react'
import { ApiError } from '../lib/api'
import { cartErrorCopy } from '../lib/cartErrors'
import { useCart } from '../context/CartContext'
import { Button } from './Button'
import { Dialog } from './Dialog'
import { QuantityStepper } from './QuantityStepper'

interface AddToCartButtonProps {
  dishId: string
  dishName: string
  compact?: boolean
}

export function AddToCartButton({ dishId, dishName, compact = false }: AddToCartButtonProps) {
  const { cart, addItem, setQty, removeItem } = useCart()
  const [busy, setBusy] = useState(false)
  const [justAdded, setJustAdded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [mismatch, setMismatch] = useState(false)

  const item = cart?.items.find((entry) => entry.dish_id === dishId)
  const cartRestaurantName = cart?.restaurant?.name ?? 'another restaurant'

  async function handleAdd(replaceCart = false) {
    setBusy(true)
    setError(null)
    try {
      await addItem(dishId, 1, replaceCart)
      setMismatch(false)
      setJustAdded(true)
      window.setTimeout(() => setJustAdded(false), 1800)
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'CART_RESTAURANT_MISMATCH') {
        setMismatch(true)
      } else {
        setError(cartErrorCopy(caught))
      }
    } finally {
      setBusy(false)
    }
  }

  async function handleQtyChange(qty: number) {
    setBusy(true)
    setError(null)
    try {
      if (qty <= 0) await removeItem(dishId)
      else await setQty(dishId, qty)
    } catch (caught) {
      setError(cartErrorCopy(caught))
    } finally {
      setBusy(false)
    }
  }

  async function handleRemove() {
    setBusy(true)
    setError(null)
    try {
      await removeItem(dishId)
    } catch (caught) {
      setError(cartErrorCopy(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={compact ? 'shrink-0' : 'mt-3'}>
      {item ? (
        <QuantityStepper
          qty={item.qty}
          onChange={handleQtyChange}
          onRemove={handleRemove}
          disabled={busy}
          itemName={dishName}
        />
      ) : (
        <Button
          variant="primary"
          size={compact ? 'sm' : 'md'}
          loading={busy}
          onClick={() => void handleAdd(false)}
          aria-label={`Add ${dishName} to cart`}
        >
          {justAdded ? (
            <>
              <Check size={15} aria-hidden="true" /> Added
            </>
          ) : (
            <>
              <Plus size={15} aria-hidden="true" /> Add
            </>
          )}
        </Button>
      )}
      {justAdded ? (
        <span className="sr-only" role="status">
          {dishName} added to cart
        </span>
      ) : null}
      {error ? (
        <p className="mt-1.5 max-w-xs text-xs font-medium text-danger" role="alert">
          {error}
        </p>
      ) : null}
      <Dialog
        open={mismatch}
        onClose={() => setMismatch(false)}
        title="Start a new cart?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setMismatch(false)}>
              Keep current cart
            </Button>
            <Button loading={busy} onClick={() => void handleAdd(true)}>
              Replace cart
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted">
          Your cart has items from <strong className="text-ink">{cartRestaurantName}</strong>. A cart
          can only hold food from one restaurant. Replace it with <strong className="text-ink">{dishName}</strong>?
        </p>
      </Dialog>
    </div>
  )
}
