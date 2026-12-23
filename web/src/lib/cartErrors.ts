import { ApiError } from './api'

const CART_ERROR_COPY: Record<string, string> = {
  ALLERGEN_CONFLICT: 'This dish contains one of your declared allergens.',
  ALLERGEN_DATA_UNVERIFIED: 'Allergen data for this dish is unverified, so it is not added.',
  DIET_CONFLICT: 'This dish does not match your profile diet.',
  RESTAURANT_CLOSED: 'This restaurant is closed right now.',
  CART_RESTAURANT_MISMATCH: 'Your cart already has food from another restaurant.',
  INVALID_INPUT: 'That quantity is not valid. Choose between 1 and 20.',
  NOT_FOUND: 'That dish is no longer available.',
  RATE_LIMITED: 'Too many requests. Wait a moment and try again.',
  NETWORK: 'Could not reach the server. Check your connection.',
}

export function cartErrorCopy(error: unknown): string {
  if (error instanceof ApiError) {
    return CART_ERROR_COPY[error.code] ?? error.message
  }
  return 'Could not update your cart. Please try again.'
}
