import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'
import { useCart } from '../context/CartContext'
import { CartPanel } from './CartPanel'

export function CartDrawer() {
  const { drawerOpen, closeDrawer, itemCount } = useCart()
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!drawerOpen) return
    const previous = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    const originalOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') closeDrawer()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = originalOverflow
      previous?.focus?.()
    }
  }, [drawerOpen, closeDrawer])

  if (!drawerOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-ink/45"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) closeDrawer()
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Your cart, ${itemCount} items`}
        className="flex h-full w-full max-w-md flex-col bg-cream shadow-lift"
      >
        <div className="flex items-center justify-between border-b border-line bg-white px-5 py-4">
          <div>
            <p className="section-eyebrow">Your cart</p>
            <h2 className="mt-0.5 font-display text-2xl font-semibold">Nearly there</h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={closeDrawer}
            className="flex h-10 w-10 items-center justify-center rounded-lg text-muted hover:bg-berry-soft hover:text-berry"
            aria-label="Close cart"
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          <CartPanel onNavigate={closeDrawer} />
        </div>
      </aside>
    </div>
  )
}
