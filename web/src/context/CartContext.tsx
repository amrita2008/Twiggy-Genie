import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { cartApi } from '../lib/api'
import type { Cart } from '../types/api'
import { useAuth } from './AuthContext'

interface CartContextValue {
  cart: Cart | null
  loading: boolean
  error: string | null
  drawerOpen: boolean
  openDrawer: () => void
  closeDrawer: () => void
  refresh: () => Promise<void>
  addItem: (dishId: string, qty?: number, replaceCart?: boolean) => Promise<Cart>
  setQty: (dishId: string, qty: number) => Promise<Cart>
  removeItem: (dishId: string) => Promise<Cart>
  clear: () => Promise<Cart>
  revision: number
  itemCount: number
}

const CartContext = createContext<CartContextValue | null>(null)

export function CartProvider({ children }: { children: ReactNode }) {
  const { status } = useAuth()
  const [cart, setCart] = useState<Cart | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [revision, setRevision] = useState(0)

  const refresh = useCallback(async () => {
    if (status !== 'authenticated') {
      setCart(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      const current = await cartApi.get()
      setCart(current)
    } catch {
      setError('Could not load your cart.')
    } finally {
      setLoading(false)
    }
  }, [status])

  useEffect(() => {
    if (status === 'authenticated') {
      void refresh()
    } else if (status === 'guest') {
      setCart(null)
      setDrawerOpen(false)
    }
  }, [status, refresh])

  const applyMutation = useCallback((next: Cart) => {
    setCart(next)
    setError(null)
    setRevision((value) => value + 1)
    return next
  }, [])

  const addItem = useCallback(
    async (dishId: string, qty = 1, replaceCart = false) => {
      const next = await cartApi.addItem(dishId, qty, replaceCart)
      return applyMutation(next)
    },
    [applyMutation],
  )

  const setQty = useCallback(
    async (dishId: string, qty: number) => {
      const next = await cartApi.setQty(dishId, qty)
      return applyMutation(next)
    },
    [applyMutation],
  )

  const removeItem = useCallback(
    async (dishId: string) => {
      const next = await cartApi.removeItem(dishId)
      return applyMutation(next)
    },
    [applyMutation],
  )

  const clear = useCallback(async () => {
    const next = await cartApi.clear()
    return applyMutation(next)
  }, [applyMutation])

  const itemCount = useMemo(
    () => (cart?.items ?? []).reduce((total, item) => total + item.qty, 0),
    [cart],
  )

  const value = useMemo<CartContextValue>(
    () => ({
      cart,
      loading,
      error,
      drawerOpen,
      openDrawer: () => setDrawerOpen(true),
      closeDrawer: () => setDrawerOpen(false),
      refresh,
      addItem,
      setQty,
      removeItem,
      clear,
      revision,
      itemCount,
    }),
    [cart, loading, error, drawerOpen, refresh, addItem, setQty, removeItem, clear, revision, itemCount],
  )

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>
}

export function useCart(): CartContextValue {
  const context = useContext(CartContext)
  if (!context) throw new Error('useCart must be used inside CartProvider')
  return context
}
