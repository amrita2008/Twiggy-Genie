import type {
  ApiErrorBody,
  Cart,
  ConversationHistoryResponse,
  ConversationSummary,
  GroupOrderCreateResponse,
  GroupOrderInvite,
  GroupOrderPreviewResponse,
  GroupOrderResponse,
  MenuResponse,
  Order,
  PasswordResetRequestResponse,
  PendingApprovalResponse,
  PreviewResponse,
  Profile,
  ProfileUpdate,
  SearchResponse,
  SignupInput,
  SignupResponse,
  User,
} from '../types/api'

export class ApiError extends Error {
  readonly code: string
  readonly status: number
  readonly details: Record<string, unknown>

  constructor(code: string, message: string, status: number, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '')

export function resolveApiUrl(path: string, base: string = API_BASE_URL): string {
  const normalizedBase = base.trim().replace(/\/+$/, '')
  if (!normalizedBase) return path
  return `${normalizedBase}${path.startsWith('/') ? path : `/${path}`}`
}

export function apiUrl(path: string): string {
  return resolveApiUrl(path)
}

type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

export interface RequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
  suppressUnauthorized?: boolean
}

async function readError(response: Response): Promise<ApiError> {
  try {
    const payload = (await response.json()) as Partial<ApiErrorBody>
    const code = payload.error?.code ?? `HTTP_${response.status}`
    const message = payload.error?.message ?? 'Request failed'
    const details = payload.error?.details ?? {}
    return new ApiError(code, message, response.status, details)
  } catch {
    return new ApiError(`HTTP_${response.status}`, 'Request failed', response.status)
  }
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const init: RequestInit = {
    method: options.method ?? 'GET',
    credentials: 'include',
    headers,
    signal: options.signal,
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(apiUrl(path), init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError('NETWORK', 'Could not reach the server', 0)
  }

  if (!response.ok) {
    const apiError = await readError(response)
    if (response.status === 401 && !options.suppressUnauthorized && unauthorizedHandler) {
      unauthorizedHandler()
    }
    throw apiError
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export function buildQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  const encoded = search.toString()
  return encoded ? `?${encoded}` : ''
}

export const authApi = {
  me: (signal?: AbortSignal) =>
    apiRequest<User>('/api/auth/me', { signal, suppressUnauthorized: true }),
  login: (email: string, password: string) =>
    apiRequest<User>('/api/auth/login', {
      method: 'POST',
      body: { email, password },
      suppressUnauthorized: true,
    }),
  signup: (input: SignupInput) =>
    apiRequest<SignupResponse>('/api/auth/signup', {
      method: 'POST',
      body: input,
      suppressUnauthorized: true,
    }),
  logout: () =>
    apiRequest<{ status: string }>('/api/auth/logout', {
      method: 'POST',
      suppressUnauthorized: true,
    }),
  forgotPassword: (email: string) =>
    apiRequest<PasswordResetRequestResponse>('/api/auth/forgot-password', {
      method: 'POST',
      body: { email },
      suppressUnauthorized: true,
    }),
  resetPassword: (token: string, newPassword: string) =>
    apiRequest<{ status: string }>('/api/auth/reset-password', {
      method: 'POST',
      body: { token, new_password: newPassword },
      suppressUnauthorized: true,
    }),
}

export const profileApi = {
  get: (signal?: AbortSignal) => apiRequest<Profile>('/api/profile', { signal }),
  update: (patch: ProfileUpdate) =>
    apiRequest<Profile>('/api/profile', { method: 'PUT', body: patch }),
}

export interface SearchParams {
  query?: string
  cuisine?: string
  veg_only?: boolean
  max_price_inr?: number
  min_rating?: number
  max_eta_min?: number
  min_spice?: number
  max_spice?: number
  include_closed?: boolean
  city?: string
  limit?: number
  offset?: number
}

export const restaurantsApi = {
  search: (params: SearchParams, signal?: AbortSignal) =>
    apiRequest<SearchResponse>(
      `/api/restaurants${buildQuery({
        query: params.query?.trim() || undefined,
        cuisine: params.cuisine || undefined,
        veg_only: params.veg_only ? true : undefined,
        max_price_inr: params.max_price_inr,
        min_rating: params.min_rating,
        max_eta_min: params.max_eta_min,
        min_spice: params.min_spice,
        max_spice: params.max_spice,
        include_closed: params.include_closed ? true : undefined,
        city: params.city || undefined,
        limit: params.limit,
        offset: params.offset,
      })}`,
      { signal },
    ),
  menu: (restaurantId: string, signal?: AbortSignal) =>
    apiRequest<MenuResponse>(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu`, {
      signal,
    }),
}

export const cartApi = {
  get: (signal?: AbortSignal) => apiRequest<Cart>('/api/cart', { signal }),
  addItem: (dishId: string, qty = 1, replaceCart = false) =>
    apiRequest<Cart>('/api/cart/items', {
      method: 'POST',
      body: { dish_id: dishId, qty, mode: 'add', replace_cart: replaceCart },
    }),
  setQty: (dishId: string, qty: number) =>
    apiRequest<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'PATCH',
      body: { qty },
    }),
  removeItem: (dishId: string) =>
    apiRequest<Cart>(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE' }),
  clear: () => apiRequest<Cart>('/api/cart', { method: 'DELETE' }),
}

export const ordersApi = {
  preview: () => apiRequest<PreviewResponse>('/api/orders/preview', { method: 'POST', body: {} }),
  place: (confirmationId: string, acknowledgeHighValue: boolean) =>
    apiRequest<Order>('/api/orders', {
      method: 'POST',
      body: { confirmation_id: confirmationId, acknowledge_high_value: acknowledgeHighValue },
    }),
  list: (signal?: AbortSignal) => apiRequest<Order[]>('/api/orders', { signal }),
  get: (orderId: string, signal?: AbortSignal) =>
    apiRequest<Order>(`/api/orders/${encodeURIComponent(orderId)}`, { signal }),
  cancel: (orderId: string) =>
    apiRequest<Order>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, { method: 'POST' }),
}

export const groupOrderApi = {
  create: (input: { restaurant_id?: string; city?: string } = {}) =>
    apiRequest<GroupOrderCreateResponse>('/api/group-orders', {
      method: 'POST',
      body: input,
    }),
  setRestaurant: (groupId: string, restaurantId: string, city?: string) =>
    apiRequest<{ group_order_id: string; restaurant: { id: string; name: string; city: string; is_open: boolean } }>(
      `/api/group-orders/${encodeURIComponent(groupId)}`,
      { method: 'PATCH', body: { restaurant_id: restaurantId, city } },
    ),
  rotateInvite: (groupId: string) =>
    apiRequest<GroupOrderInvite>(`/api/group-orders/${encodeURIComponent(groupId)}/invite`, {
      method: 'POST',
    }),
  revokeInvite: (groupId: string) =>
    apiRequest<{ group_order_id: string; revoked: boolean }>(
      `/api/group-orders/${encodeURIComponent(groupId)}/invite`,
      { method: 'DELETE' },
    ),
  join: (token: string) =>
    apiRequest<{ group_order_id: string; joined?: boolean; rejoined?: boolean; already_joined?: boolean }>(
      '/api/group-orders/join',
      { method: 'POST', body: { token } },
    ),
  get: (groupId: string, signal?: AbortSignal) =>
    apiRequest<GroupOrderResponse>(`/api/group-orders/${encodeURIComponent(groupId)}`, { signal }),
  addItem: (groupId: string, dishId: string, qty = 1) =>
    apiRequest<{ item_id: string; added: boolean }>(`/api/group-orders/${encodeURIComponent(groupId)}/items`, {
      method: 'POST',
      body: { dish_id: dishId, qty },
    }),
  updateItem: (groupId: string, itemId: string, qty: number) =>
    apiRequest<{ item_id: string; updated: boolean }>(
      `/api/group-orders/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      { method: 'PATCH', body: { qty } },
    ),
  removeItem: (groupId: string, itemId: string) =>
    apiRequest<{ removed: boolean }>(
      `/api/group-orders/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' },
    ),
  close: (groupId: string) =>
    apiRequest<{ group_order_id: string; status: string }>(
      `/api/group-orders/${encodeURIComponent(groupId)}/close`,
      { method: 'POST' },
    ),
  preview: (groupId: string, budgetInr?: number) =>
    apiRequest<GroupOrderPreviewResponse>(
      `/api/group-orders/${encodeURIComponent(groupId)}/preview`,
      { method: 'POST', body: budgetInr === undefined ? {} : { budget_inr: budgetInr } },
    ),
  place: (
    groupId: string,
    confirmationId: string,
    approve: boolean,
    acknowledgeHighValueTotalInr?: number,
  ) =>
    apiRequest<Order>(`/api/group-orders/${encodeURIComponent(groupId)}/place`, {
      method: 'POST',
      body: {
        confirmation_id: confirmationId,
        approve,
        ...(acknowledgeHighValueTotalInr === undefined
          ? {}
          : { acknowledge_high_value_total_inr: acknowledgeHighValueTotalInr }),
      },
    }),
}

export const agentApi = {
  createConversation: () =>
    apiRequest<ConversationSummary>('/api/agent/conversations', { method: 'POST' }),
  listConversations: (signal?: AbortSignal) =>
    apiRequest<ConversationSummary[]>('/api/agent/conversations', { signal }),
  history: (conversationId: string, signal?: AbortSignal) =>
    apiRequest<ConversationHistoryResponse>(
      `/api/agent/conversations/${encodeURIComponent(conversationId)}/history`,
      { signal },
    ),
  pendingApproval: (conversationId: string, signal?: AbortSignal) =>
    apiRequest<PendingApprovalResponse>(
      `/api/agent/conversations/${encodeURIComponent(conversationId)}/pending-approval`,
      { signal },
    ),
}

export function userFacingError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'NETWORK') return 'Could not reach the server. Check your connection and try again.'
    return error.message
  }
  if (error instanceof DOMException && error.name === 'AbortError') return 'Request cancelled.'
  return 'Something went wrong. Please try again.'
}
