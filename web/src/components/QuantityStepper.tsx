import { Minus, Plus, Trash2 } from 'lucide-react'

interface QuantityStepperProps {
  qty: number
  onChange: (qty: number) => void
  onRemove?: () => void
  disabled?: boolean
  itemName: string
}

export function QuantityStepper({
  qty,
  onChange,
  onRemove,
  disabled = false,
  itemName,
}: QuantityStepperProps) {
  return (
    <div className="inline-flex items-center gap-1 rounded-lg border border-berry/20 bg-white p-0.5">
      {qty <= 1 && onRemove ? (
        <button
          type="button"
          onClick={onRemove}
          disabled={disabled}
          aria-label={`Remove ${itemName}`}
          className="flex h-8 w-8 items-center justify-center rounded-md text-danger hover:bg-rose-50 disabled:opacity-50"
        >
          <Trash2 size={14} aria-hidden="true" />
        </button>
      ) : (
        <button
          type="button"
          onClick={() => (qty <= 1 ? onRemove?.() : onChange(qty - 1))}
          disabled={disabled}
          aria-label={qty <= 1 ? `Remove ${itemName}` : `Decrease ${itemName} quantity`}
          className="flex h-8 w-8 items-center justify-center rounded-md text-berry hover:bg-berry-soft disabled:opacity-50"
        >
          <Minus size={14} aria-hidden="true" />
        </button>
      )}
      <span className="min-w-6 text-center text-sm font-bold tabular-nums" aria-label={`${itemName} quantity`}>
        {qty}
      </span>
      <button
        type="button"
        onClick={() => onChange(qty + 1)}
        disabled={disabled || qty >= 20}
        aria-label={`Increase ${itemName} quantity`}
        className="flex h-8 w-8 items-center justify-center rounded-md text-berry hover:bg-berry-soft disabled:opacity-50"
      >
        <Plus size={14} aria-hidden="true" />
      </button>
    </div>
  )
}
