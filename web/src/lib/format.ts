import type { OrderStatus } from '../types/api'

export function formatInr(value: number): string {
  return `₹${new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(value)}`
}

export function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds))
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

export function formatDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
}

export function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
}

export const ORDER_STATUS_LABEL: Record<OrderStatus, string> = {
  PLACED: 'Order placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
}

export const ORDER_STATUS_STEPS: OrderStatus[] = [
  'PLACED',
  'ACCEPTED',
  'PREPARING',
  'OUT_FOR_DELIVERY',
  'DELIVERED',
]

export const DIET_LABEL: Record<string, string> = {
  veg: 'Vegetarian',
  vegan: 'Vegan',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Non-vegetarian',
}

export const ALLERGEN_LABEL: Record<string, string> = {
  peanut: 'Peanut',
  tree_nut: 'Tree nuts',
  dairy: 'Dairy',
  gluten: 'Gluten',
  soy: 'Soy',
  egg: 'Egg',
  shellfish: 'Shellfish',
}

export function allergenLabel(token: string): string {
  return ALLERGEN_LABEL[token] ?? token.replaceAll('_', ' ')
}

export function dietLabel(value: string): string {
  return DIET_LABEL[value] ?? value
}

export function statusTone(status: OrderStatus): string {
  if (status === 'DELIVERED') return 'bg-emerald-50 text-success border-emerald-200'
  if (status === 'CANCELLED') return 'bg-rose-50 text-danger border-rose-200'
  if (status === 'OUT_FOR_DELIVERY') return 'bg-orange-50 text-warning border-orange-200'
  return 'bg-berry-soft text-berry border-berry/15'
}

export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune']

export const CUISINES = [
  'South Indian',
  'North Indian',
  'Biryani',
  'Chinese',
  'Street Food',
  'Healthy',
  'Seafood',
  'Desserts',
]

export const KNOWN_ALLERGENS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

export const DIETS = ['veg', 'vegan', 'jain', 'eggetarian', 'nonveg'] as const
