export type Diet = 'veg' | 'vegan' | 'jain' | 'eggetarian' | 'nonveg'

export interface User {
  user_id: string
  email: string
}

export interface Profile {
  user_id: string
  address: string | null
  city: string
  lat: number | null
  lng: number | null
  diet: Diet
  allergens: string[]
  default_budget_inr: number
}

export interface SignupProfileInput {
  address?: string | null
  city: string
  lat?: number | null
  lng?: number | null
  diet: Diet
  allergens: string[]
  default_budget_inr: number
}

export interface SignupInput {
  email: string
  password: string
  profile: SignupProfileInput
}

export interface PasswordResetRequestResponse {
  status: string
  message: string
}

export interface SignupResponse {
  user_id: string
  email: string
  profile: Profile
}

export interface ProfileUpdate {
  address?: string | null
  city?: string
  lat?: number | null
  lng?: number | null
  diet?: Diet
  allergens?: string[]
  default_budget_inr?: number
}

export type AllergenInfo = 'verified' | 'unverified'

export interface DishBrief {
  dish_id: string
  name: string
  price_inr: number
  spice_level: number
  kind: 'veg' | 'egg' | 'nonveg' | string
  jain_friendly: boolean
  prep_time_min: number
  allergen_info: AllergenInfo
  allergens: string[] | null
  vegan_compatible: boolean | null
  description_clean: string | null
}

export interface MenuDish extends DishBrief {
  safe_for_you: boolean
}

export interface RestaurantResult {
  restaurant_id: string
  name: string
  cuisines: string[]
  rating: number | null
  is_open: boolean
  distance_km: number
  eta_min: number
  description_clean: string | null
  matching_dishes: DishBrief[]
}

export interface AppliedProfile {
  diet: Diet
  allergens: string[]
}

export interface SearchAvailability {
  city_restaurant_count: number
  matching_restaurant_count: number
  open_matching_count: number
  closed_matching_count: number
  all_matching_closed: boolean
  next_opening_at: string | null
}

export interface SearchResponse {
  results: RestaurantResult[]
  hidden_for_safety: number
  hidden_unverified: number
  applied_profile: AppliedProfile
  availability?: SearchAvailability
}

export interface MenuRestaurant {
  id: string
  name: string
  is_open: boolean
  eta_min: number
  description_clean: string | null
}

export interface MenuResponse {
  restaurant: MenuRestaurant
  dishes: MenuDish[]
  hidden_for_safety: number
  hidden_unverified: number
}

export interface CartRestaurant {
  id: string
  name: string
  is_open: boolean
}

export interface CartItem {
  dish_id: string
  name: string
  qty: number
  unit_price_inr: number
  line_total_inr: number
}

export interface Cart {
  restaurant: CartRestaurant | null
  items: CartItem[]
  subtotal_inr: number
  eta_min: number
  budget_inr: number
  over_budget: boolean
  high_value: boolean
  delivery_address: string
}

export interface PreviewResponse {
  confirmation_id: string
  expires_at: string
  summary: string
  total_inr: number
  eta_min: number
  delivery_address: string
  over_budget: boolean
  amount_over_inr: number
  budget_inr: number
  requires_high_value_ack: boolean
  warnings: string[]
  instructions_for_assistant: string
}

export interface OrderItem {
  dish_id: string
  name: string
  qty: number
  unit_price_inr: number
  line_total_inr: number
  user_id?: string | null
}

export interface OrderEvent {
  status: OrderStatus
  at: string
}

export type OrderStatus =
  | 'PLACED'
  | 'ACCEPTED'
  | 'PREPARING'
  | 'OUT_FOR_DELIVERY'
  | 'DELIVERED'
  | 'CANCELLED'

export interface Order {
  id: string
  restaurant_id: string
  restaurant_name: string
  status: OrderStatus
  total_inr: number
  eta_min: number
  eta_minutes_remaining: number
  delivery_address: string
  placed_at: string
  cancelled_at: string | null
  items: OrderItem[]
  history: OrderEvent[]
  group_order_id?: string | null
}

export interface OrderUpdateEvent {
  order_id: string
  status: OrderStatus
  eta_min: number
  eta_minutes_remaining: number
  restaurant_name: string
  history: OrderEvent[]
}

export interface ConversationSummary {
  conversation_id: string
}

export interface HistoryMessage {
  role: string
  content: Record<string, unknown> | string
  created_at: string
}

export interface ConversationHistoryResponse {
  messages: HistoryMessage[]
}

export interface AgentApprovalData {
  confirmation_id: string
  expires_at: string
  summary: string | null
  total_inr: number | null
  eta_min: number | null
  delivery_address: string | null
  requires_high_value_ack: boolean
  warnings: string[]
}

export interface RecoveredApproval {
  status: 'pending' | 'expired' | 'stale' | 'used' | 'invalid'
  stage: 'awaiting_approval' | 'awaiting_high_value_ack' | 'approved' | null
  confirmation_id: string
  expires_at: string
  restaurant: { id: string; name: string } | null
  items: CartItem[]
  total_inr: number | null
  eta_min: number | null
  delivery_address: string | null
  summary: string | null
  warnings: string[]
  over_budget: boolean
  amount_over_inr: number
  budget_inr: number | null
  requires_high_value_ack: boolean
  existing_order_id: string | null
}

export interface PendingApprovalResponse {
  approval: RecoveredApproval | null
}

export interface AgentToolError {
  code: string
  message: string
  retryable?: boolean
}

export interface AgentToolResult {
  tool: string
  ok: boolean
  result?: Record<string, unknown>
  error?: AgentToolError
}

export interface AgentToolCall {
  tool: string
  arguments?: Record<string, unknown>
}

export interface AgentMessageComplete {
  text: string
  conversation_id: string
  duplicate?: boolean
  requires_approval?: boolean
}

export type AgentSsePayload =
  | { event: 'message_start'; event_id: string; data: { conversation_id: string; prompt_version?: string } }
  | { event: 'assistant_delta'; event_id: string; data: { text: string } }
  | { event: 'tool_call'; event_id: string; data: AgentToolCall }
  | { event: 'tool_result'; event_id: string; data: AgentToolResult }
  | { event: 'approval_required'; event_id: string; data: AgentApprovalData }
  | { event: 'message_complete'; event_id: string; data: AgentMessageComplete }
  | { event: 'error'; event_id: string; data: { code: string; message: string } }

export interface GroupOrderItem {
  id: string
  dish_id: string
  dish_name: string
  qty: number
  added_by_user_id: string | null
  added_by_label?: string | null
  unit_price_inr: number
  line_total_inr: number
  spice_level: number
  kind: string
}

export interface GroupOrderParticipant {
  user_id: string
  role: string
  label?: string
  joined_at: string
}

export interface GroupOrderRestaurant {
  id: string
  name: string
  city: string
  is_open: boolean
}

export interface GroupOrderInvite {
  token: string
  expires_at: string | null
  revoked_at: string | null
  url: string
}

export interface GroupOrderTrackingEvent {
  status: string
  at: string
}

export interface GroupOrderTracking {
  order_id: string
  status: string
  eta_min: number
  eta_minutes_remaining: number
  history: GroupOrderTrackingEvent[]
}

export interface GroupOrderCreateResponse {
  group_order_id: string
  token: string
  status: string
  host_user_id: string
  created_at: string
  token_expires_at: string | null
  invite_url: string
  restaurant: GroupOrderRestaurant | null
}

export interface GroupOrderResponse {
  group_order_id: string
  status: string
  host_user_id: string
  is_host: boolean
  participants: GroupOrderParticipant[]
  items: GroupOrderItem[]
  total_inr: number
  restaurant?: GroupOrderRestaurant | null
  invite?: GroupOrderInvite | null
  tracking?: GroupOrderTracking | null
  created_at: string
  order_id?: string | null
}

export interface GroupOrderPreviewResponse {
  group_order_id: string
  confirmation_id: string
  expires_at: string
  summary: string
  subtotal_inr: number
  total_inr: number
  eta_min: number
  delivery_address: string
  budget_inr: number
  over_budget: boolean
  amount_over_inr: number
  requires_high_value_ack: boolean
  warnings: string[]
  item_count: number
  participants: number
  instructions_for_assistant: string
}

export interface GroupOrderUpdate {
  group_id: string
  status: string
  host_user_id: string
  is_host: boolean
  order_id?: string | null
  participant_count: number
  items: GroupOrderItem[]
  total_inr: number
}

export interface ApiErrorBody {
  error: {
    code: string
    message: string
    details?: Record<string, unknown>
  }
}
