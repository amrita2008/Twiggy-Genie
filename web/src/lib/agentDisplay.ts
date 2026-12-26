import { formatInr } from './format'

export const TOOL_LABELS: Record<string, string> = {
  search_restaurants: 'Searching restaurants',
  get_menu: 'Reading the menu',
  add_to_cart: 'Updating your cart',
  view_cart: 'Checking your cart',
  preview_order: 'Preparing your order summary',
  place_order: 'Placing your order',
  track_order: 'Checking your order',
  cancel_order: 'Cancelling your order',
  create_group_order: 'Starting a group order',
  join_group_order: 'Joining a group order',
  view_group_order: 'Checking the group order',
  add_group_order_item: 'Adding a group item',
  update_group_order_item: 'Updating a group item',
  remove_group_order_item: 'Removing a group item',
  close_group_order: 'Closing the group order',
  preview_group_order: 'Preparing the group summary',
  place_group_order: 'Placing the group order',
  track_group_order: 'Tracking the group order',
}

export function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? 'Working on your request'
}

const SAFETY_CODES = new Set([
  'ALLERGEN_CONFLICT',
  'ALLERGEN_DATA_UNVERIFIED',
  'DIET_CONFLICT',
  'RESTAURANT_CLOSED',
  'PLACE_ORDER_REQUIRES_APPROVAL',
  'HIGH_VALUE_ACK_REQUIRED',
  'APPROVAL_CONFIRMATION_MISMATCH',
  'CANCEL_ORDER_REQUIRES_EXPLICIT_INTENT',
  'CONFIRMATION_CART_CHANGED',
  'CONFIRMATION_EXPIRED',
  'CONFIRMATION_USED',
  'CONFIRMATION_NOT_FOUND',
  'CART_RESTAURANT_MISMATCH',
  'PLACE_GROUP_ORDER_REQUIRES_APPROVAL',
  'INVITATION_INVALID',
  'INVITATION_EXPIRED',
  'INVITATION_REVOKED',
  'GROUP_ORDER_ALREADY_PLACED',
])

const SAFETY_COPY: Record<string, string> = {
  ALLERGEN_CONFLICT: 'This dish contains one of your declared allergens.',
  ALLERGEN_DATA_UNVERIFIED: 'Allergen data for this dish is unverified, so it was not used.',
  DIET_CONFLICT: 'This dish does not match your diet.',
  RESTAURANT_CLOSED: 'This restaurant is closed right now.',
  PLACE_ORDER_REQUIRES_APPROVAL: 'An order needs your explicit approval first.',
  HIGH_VALUE_ACK_REQUIRED: 'A separate high-value acknowledgement is required.',
  APPROVAL_CONFIRMATION_MISMATCH: 'This approval does not match the current order.',
  CANCEL_ORDER_REQUIRES_EXPLICIT_INTENT: 'Cancellation needs a clear request to cancel that order.',
  CONFIRMATION_CART_CHANGED: 'Your cart changed after the order preview.',
  CONFIRMATION_EXPIRED: 'This order confirmation expired.',
  CONFIRMATION_USED: 'This confirmation was already used.',
  CONFIRMATION_NOT_FOUND: 'This order confirmation is no longer available.',
  CART_RESTAURANT_MISMATCH: 'Your cart already has food from another restaurant.',
  PLACE_GROUP_ORDER_REQUIRES_APPROVAL: 'The host needs to approve the exact group order first.',
  INVITATION_INVALID: 'This invitation link is not valid.',
  INVITATION_EXPIRED: 'This invitation link has expired.',
  INVITATION_REVOKED: 'This invitation link was revoked.',
  GROUP_ORDER_ALREADY_PLACED: 'This group order was already placed.',
  REPEATED_TOOL_CALL: 'Genie stopped because it repeated the same action.',
  MAX_AGENT_STEPS: 'Genie reached the step limit for this request.',
  RATE_LIMITED: 'Too many requests. Wait a moment and try again.',
  INVALID_TOOL_ARGUMENTS: 'Genie sent an invalid tool request, so it was stopped.',
}

export function isSafetyCode(code: string): boolean {
  return SAFETY_CODES.has(code) || code.startsWith('UNKNOWN_TOOL:')
}

export function friendlyToolError(code: string): string {
  if (SAFETY_COPY[code]) return SAFETY_COPY[code]
  if (code.startsWith('UNKNOWN_TOOL:')) return 'That action is not available.'
  if (code.startsWith('MCP_')) return 'The food service did not respond. Please try again.'
  return 'That action could not be completed.'
}

export function assistantErrorCopy(code: string, message?: string): string {
  const copy: Record<string, string> = {
    LLM_NOT_CONFIGURED:
      'Genie is not configured on this server yet. You can still browse menus and place orders from your cart.',
    RATE_LIMITED: 'Too many requests. Wait a moment and try again.',
    LLM_PROVIDER_ERROR: 'Genie could not reach the assistant provider. Your cart is unchanged.',
    LLM_TIMEOUT: 'Genie took too long to respond. Your cart is unchanged.',
    NETWORK: 'Could not reach the server. Check your connection and try again.',
    SSE_INTERRUPTED: 'The assistant response was interrupted. Check your cart or orders before you retry.',
    SSE_UNAVAILABLE: 'Streaming is not available in this browser.',
    INVALID_SSE: 'The assistant response could not be read.',
    MAX_AGENT_STEPS: 'Genie reached the step limit for this request. Try a narrower request.',
    REPEATED_TOOL_CALL: 'Genie stopped because it repeated the same action. Try rephrasing your request.',
    UNAUTHENTICATED: 'Your session expired. Log in again to continue.',
  }
  if (copy[code]) return copy[code]
  if (message && message.trim()) return message
  return 'Genie could not complete that request.'
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
    return value as Record<string, unknown>
  }
  return null
}

export function summarizeToolResult(tool: string, result: unknown): string {
  const data = asRecord(result)
  if (!data) return 'Done'
  switch (tool) {
    case 'search_restaurants': {
      const results = data.results
      if (Array.isArray(results)) {
        return results.length === 0
          ? 'No matching restaurants found'
          : `${results.length} ${results.length === 1 ? 'restaurant' : 'restaurants'} found`
      }
      return 'Search complete'
    }
    case 'get_menu': {
      const restaurant = asRecord(data.restaurant)
      const name = restaurant && typeof restaurant.name === 'string' ? restaurant.name : null
      return name ? `Menu for ${name} is ready` : 'Menu loaded'
    }
    case 'add_to_cart':
    case 'view_cart': {
      const subtotal = typeof data.subtotal_inr === 'number' ? data.subtotal_inr : null
      const items = Array.isArray(data.items) ? data.items.length : null
      if (subtotal !== null) {
        const count = items !== null ? `${items} ${items === 1 ? 'dish' : 'dishes'} · ` : ''
        return `${count}Cart total ${formatInr(subtotal)}`
      }
      return 'Cart updated'
    }
    case 'preview_order': {
      const total = typeof data.total_inr === 'number' ? data.total_inr : null
      const highValue = data.requires_high_value_ack === true
      if (total !== null) {
        return `Summary ready · ${formatInr(total)}${highValue ? ' · high value' : ''}`
      }
      return 'Order summary ready'
    }
    case 'place_order': {
      const status = typeof data.status === 'string' ? data.status.replaceAll('_', ' ').toLowerCase() : ''
      return status === 'placed' ? 'Order placed and confirmed' : 'Order request completed'
    }
    case 'track_order': {
      const status = typeof data.status === 'string' ? data.status.replaceAll('_', ' ').toLowerCase() : ''
      const remaining =
        typeof data.eta_minutes_remaining === 'number'
          ? ` · ${data.eta_minutes_remaining} min remaining`
          : ''
      return status ? `Status: ${status}${remaining}` : 'Order status checked'
    }
    case 'cancel_order': {
      const status = typeof data.status === 'string' ? data.status.replaceAll('_', ' ').toLowerCase() : ''
      return status === 'cancelled' ? 'Order cancelled' : 'Cancellation request completed'
    }
    case 'create_group_order': {
      const url = typeof data.invite_url === 'string' ? data.invite_url : null
      return url ? `Group created · ${url}` : 'Group order created'
    }
    case 'join_group_order':
      return 'Joined the group order'
    case 'view_group_order':
    case 'track_group_order': {
      const total = typeof data.total_inr === 'number' ? data.total_inr : null
      const status = typeof data.status === 'string' ? data.status.replaceAll('_', ' ').toLowerCase() : ''
      if (total !== null) return `Group total ${formatInr(total)}${status ? ` · ${status}` : ''}`
      return status ? `Group status: ${status}` : 'Group order checked'
    }
    case 'add_group_order_item':
      return typeof data.dish_name === 'string' ? `Added ${data.dish_name}` : 'Group item added'
    case 'update_group_order_item':
    case 'remove_group_order_item':
      return 'Group cart updated'
    case 'close_group_order':
      return 'Group order closed'
    case 'preview_group_order': {
      const total = typeof data.total_inr === 'number' ? data.total_inr : null
      const highValue = data.requires_high_value_ack === true
      return total !== null
        ? `Group summary ready · ${formatInr(total)}${highValue ? ' · high value' : ''}`
        : 'Group summary ready'
    }
    case 'place_group_order': {
      const order = asRecord(data.order)
      const status = order && typeof order.status === 'string' ? order.status : ''
      return status === 'PLACED' ? 'Group order placed and confirmed' : 'Group order request completed'
    }
    default:
      return 'Done'
  }
}
