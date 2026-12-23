export type ProfileDiet = "veg" | "jain" | "eggetarian" | "nonveg";
export type DishVegType = "veg" | "egg" | "nonveg";
export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export interface ProfileResponse {
  user_id: string;
  email: string;
  full_name: string | null;
  is_eval_user: boolean;
  diet: ProfileDiet;
  allergens: string[];
  city: string;
  budget_inr: number | null;
  default_address_id: string | null;
}

export interface AddressResponse {
  id: string;
  user_id: string;
  label: string;
  street_line: string;
  city: string;
  lat: number;
  lng: number;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  user: {
    id: string;
    email: string;
    full_name: string | null;
    is_eval_user: boolean;
    profile: {
      diet: ProfileDiet;
      allergens: string[];
      city: string;
      budget_inr: number | null;
      default_address_id: string | null;
    };
  };
}

export interface AvailabilityResponse {
  status: string;
  is_open_flag: boolean;
  is_within_open_hours: boolean | null;
  is_orderable: boolean;
  reason: string | null;
}

export interface DishResponse {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: DishVegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  allergen_metadata_status: "listed" | "unknown_empty";
  allergen_metadata_note: string | null;
  price_inr: number;
  prep_minutes: number;
  eta_minutes: number | null;
  rating: number;
  safety_status: "safe" | "blocked" | "uncertain";
  safety_reasons: string[];
}

export interface RestaurantItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_untrusted: boolean;
  rating: number;
  open_hours: string;
  is_open: boolean;
  availability: AvailabilityResponse;
  price_band: number;
  eta_minutes: number | null;
  distance_km: number | null;
  within_profile_budget?: boolean | null;
  matching_dishes?: DishResponse[];
}

export interface RestaurantListResponse {
  items: RestaurantItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantItem & { dish_count: number };
  dishes: DishResponse[];
  allergen_disclaimer: string;
}

export interface PriceDelta {
  dish_id: string;
  name: string;
  previous_unit_price_inr: number;
  current_unit_price_inr: number;
}

export interface CartItem {
  dish_id: string;
  name: string;
  veg_type: DishVegType;
  jain_friendly: boolean;
  allergens: string[];
  allergen_metadata_status: "listed" | "unknown_empty";
  unit_price_inr: number;
  previous_unit_price_inr: number | null;
  quantity: number;
  line_total_inr: number;
  prep_minutes: number;
}

export interface CartSnapshot {
  cart_id: string;
  version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_city: string | null;
  is_open: boolean | null;
  items: CartItem[];
  subtotal_inr: number;
  delivery_fee_inr: number;
  tax_inr: number;
  grand_total_inr: number;
  eta_minutes: number | null;
  price_changed: boolean;
  price_deltas: PriceDelta[];
  warnings: string[];
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  delivery_city: string;
  items: Array<{
    dish_id: string;
    name: string;
    quantity: number;
    unit_price_inr: number;
    line_total_inr: number;
  }>;
  subtotal_inr: number;
  delivery_fee_inr: number;
  tax_inr: number;
  grand_total_inr: number;
  eta_minutes: number;
  location_source: string;
  requires_high_value_approval: boolean;
  price_changed: boolean;
  price_deltas: PriceDelta[];
  expires_at: string;
  warnings: string[];
}

export interface OrderItemResponse {
  dish_id: string;
  dish_name_snapshot: string;
  veg_type_snapshot: DishVegType;
  jain_friendly_snapshot: boolean;
  allergens_snapshot: string[];
  unit_price_inr: number;
  quantity: number;
  line_total_inr: number;
}

export interface OrderStatusEvent {
  from_status: OrderStatus | null;
  to_status: OrderStatus;
  actor: string;
  note: string | null;
  created_at: string;
}

export interface OrderSummary {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: OrderStatus;
  subtotal_inr: number;
  delivery_fee_inr: number;
  tax_inr: number;
  grand_total_inr: number;
  eta_minutes: number;
  delivery_city: string;
  delivery_address_snapshot: string | null;
  location_source: string;
  high_value_approved: boolean;
  cancelled_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface OrderDetail extends OrderSummary {
  items: OrderItemResponse[];
  timeline: OrderStatusEvent[];
}

export interface OrderListResponse {
  items: OrderSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface ToolTraceEntry {
  node: string;
  tool_name: string | null;
  latency_ms: number;
  outcome: string;
  error_code: string | null;
}

export interface AgentChatResponse {
  thread_id: string;
  assistant_reply: string;
  workflow_status: string;
  interrupted: boolean;
  pending_preview: OrderPreviewResponse | null;
  requires_high_value_approval: boolean;
  current_order: OrderDetail | null;
  tool_trace: ToolTraceEntry[];
  error: { error_code: string; message: string; retryable?: boolean } | null;
}

export interface ConversationSummary {
  thread_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessageItem {
  id: string;
  role: "user" | "assistant" | string;
  content: string;
  tool_calls_json: Record<string, unknown> | null;
  created_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ConversationMessageItem[];
}

export type StreamEventType =
  | "stream.started"
  | "agent.status"
  | "tool.started"
  | "tool.completed"
  | "tool.failed"
  | "tool.retry"
  | "response.delta"
  | "cart.updated"
  | "approval.required"
  | "stream.completed"
  | "stream.error";

export interface AgentStreamEvent {
  event_id: string;
  stream_id: string;
  conversation_id: string | null;
  sequence: number;
  timestamp: string;
  schema_version: "1.0";
  type: StreamEventType;
  data: Record<string, unknown>;
}

export interface LiveTimelineEntry {
  id: string;
  kind: "status" | "tool" | "approval";
  label: string;
  status: "running" | "completed" | "failed" | "retrying";
  latencyMs?: number;
  summary?: string;
  errorCode?: string;
}
