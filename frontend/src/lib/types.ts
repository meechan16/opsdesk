export type Role = 'AGENCY' | 'AGENT' | 'ESCALATION_MANAGER' | 'LEAD'
export type Status = 'NEW' | 'OPEN' | 'PENDING' | 'ESCALATED' | 'RESOLVED' | 'CLOSED'
export type Priority = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type SLAStatus = 'ON_TRACK' | 'AT_RISK' | 'BREACHED' | 'PAUSED' | 'RESOLVED'
export type Urgency = 'NORMAL' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export interface Capabilities {
  create_tickets: boolean
  view_org_queue: boolean
  assign_tickets: boolean
  reassign_tickets: boolean
  initiate_escalation: boolean
  manage_escalations: boolean
  view_insights: 'full' | 'limited' | 'none'
  manage_agents: boolean
  view_audit_logs: 'full' | 'limited' | 'none'
  manage_settings: boolean
  view_conversations: boolean
}

export interface User {
  id: string
  name: string
  email: string
  role: Role
  agency: string | null
  agency_name: string | null
  region: string
  countries: string[]
  expertise: string[]
  availability: string
  max_workload: number
  seniority: number
  title: string
  capabilities: Capabilities
}

export interface UserBrief {
  id: string
  name: string
  email: string
  role: Role
  region: string
  availability: string
  title: string
}

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export interface TicketListItem {
  id: string
  ticket_number: string
  title: string
  agency: string
  agency_name: string
  agency_region: string
  tboh: string
  category: string
  intent: string
  priority: Priority
  status: Status
  classification_status: 'MANUAL' | 'AI_CONFIRMED' | 'NEEDS_REVIEW'
  assigned_agent: UserBrief | null
  supplier: string | null
  supplier_name: string | null
  checkin_date: string | null
  lcd: string | null
  created_at: string
  updated_at: string
  resolved_at: string | null
  sla_status: SLAStatus | null
  travel_urgency: Urgency | null
  risk_score: number | null
  resolution_deadline: string | null
  relevance?: number
  match_reasons?: string[]
  archived_at?: string | null
}

export interface SmartSearchMeta {
  query: string
  languages: string[]
  engine: string
  english: string
  concepts: { key: string; label: string }[]
  intents: { value: string; label: string; weight: number }[]
  keywords: string[]
  fallback?: 'keyword'
}

export interface TicketSearchPage extends Paginated<TicketListItem> {
  search?: SmartSearchMeta
}

export interface SLARecord {
  response_deadline: string
  resolution_deadline: string
  sla_status: SLAStatus
  travel_urgency: Urgency
  risk_score: number
  reasons: string[]
  response_met: boolean | null
  resolution_met: boolean | null
  escalation_recommended: boolean
  last_calculated_at: string
}

export interface Escalation {
  id: string
  ticket: string
  ticket_number: string
  ticket_title: string
  ticket_status: Status
  ticket_priority: Priority
  agency_name: string
  reason: string
  reason_label: string
  details: string
  escalated_by: UserBrief | null
  previous_owner: UserBrief | null
  assigned_manager: UserBrief | null
  current_owner: UserBrief | null
  status: 'OPEN' | 'IN_REVIEW' | 'RESOLVED'
  resolution_notes: string
  created_at: string
  resolved_at: string | null
  sla_status: SLAStatus | null
  travel_urgency: Urgency | null
  checkin_date: string | null
}

export interface TicketDetail extends TicketListItem {
  description: string
  sla: SLARecord | null
  created_by: UserBrief | null
  allowed_transitions: Status[]
  agency_country: string
  agency_code: string
  classification_confidence: number | null
  first_response_at: string | null
  ai_summary: string
  context_summary: string
  resolution_summary: string
  open_escalation: Escalation | null
  product_link: string
  csat: { rating: number; comment: string; created_at: string } | null
  themes: { theme: string; source: 'TICKET' | 'CONVERSATION' | 'NOTE' }[]
}

export interface RelatedTicket {
  id: string
  ticket_number: string
  title: string
  status: Status
  intent: string
  priority: Priority
  tboh: string
  created_at: string
  agency_name: string
  relationship_type: string
  reasons: string[]
  confidence: number
  stored: boolean
}

export interface TimelineItem {
  id: string
  kind: 'event' | 'note'
  action: string
  summary: string
  actor: string
  actor_role: Role | null
  metadata: Record<string, unknown>
  is_internal: boolean
  timestamp: string
}

export interface RoutingCandidate {
  agent_id: string
  name: string
  region: string
  availability: string
  current_workload: number
  max_workload: number
  eligible: boolean
  score: number
  breakdown: Record<string, number>
  reasons: string[]
  exclusion: string | null
  shift?: ShiftNow | null
}

export interface ShiftNow {
  on_shift: boolean
  minutes_left: number
  ending_soon: boolean
  local_time: string
  window: string
}

export interface RoutingResult {
  recommended: RoutingCandidate | null
  candidates: RoutingCandidate[]
  weights: Record<string, number>
  explanation: string
  narrative?: string
}

export interface EscalationRecommendation {
  recommended: boolean
  reason: string | null
  reason_label: string | null
  explanation: string[]
  travel_urgency: Urgency
  sla_status: SLAStatus
  manager: { id: string; name: string; region: string } | null
}

export interface Assignment {
  id: string
  previous_agent: UserBrief | null
  new_agent: UserBrief | null
  assigned_by: UserBrief | null
  method: string
  routing_score: number | null
  routing_reason: string[]
  assigned_at: string
}

export interface Intelligence {
  summary: string
  context: string
  next_actions: { code: string; label: string }[]
  escalation: EscalationRecommendation
  routing: RoutingResult
  last_assignment: Assignment | null
  sla_explanation: {
    status: SLAStatus
    urgency: Urgency
    risk_score: number
    reasons: string[]
    metrics: Record<string, number | null>
    response_deadline: string
    resolution_deadline: string
  }
  classification: { intent: string; category: string; priority: string; confidence: number; reasoning: string } | null
  classification_provider: string | null
}

export interface Agency {
  id: string
  name: string
  agency_code: string
  country: string
  region: string
  email: string
  phone: string
  tier: string
  created_at: string
  total_tickets: number
  open_tickets: number
  avg_resolution_hours: number | null
  last_activity: string | null
  sla_compliance?: number | null
  escalations?: number
  breached_open?: number
}

export interface SupplierContact {
  id: string
  name: string
  email: string
  role: string
}
export interface Supplier {
  id: string
  name: string
  supplier_code: string
  supplier_type: string
  region: string
  contact_email: string
  status: string
  contacts: SupplierContact[]
}

export interface Recipient {
  id: string
  recipient_type: string
  recipient_reference: string
  name: string
  email: string
  created_at: string
  portal_token?: string
}
export interface Message {
  id: string
  sender: string | null
  sender_name: string
  content: string
  visibility: 'INTERNAL_NOTE' | 'EXTERNAL_MESSAGE'
  direction: 'OUTBOUND' | 'INBOUND'
  delivery_status: string
  ai_drafted: boolean
  approved_by_name: string | null
  recipients_snapshot: string[]
  created_at: string
}
export interface Conversation {
  id: string
  ticket: string | null
  ticket_number: string | null
  ticket_owner: string | null
  supplier: string | null
  supplier_name: string | null
  conversation_type: 'INTERNAL' | 'SUPPLIER' | 'AGENCY'
  subject: string
  status: string
  created_by: string
  created_by_name: string | null
  created_at: string
  last_message_at: string | null
  recipients: Recipient[]
  message_count: number
  messages?: Message[]
  response_tracking?: { awaiting_response: boolean; hours_waiting: number; recommend_follow_up: boolean; summary: string }
}

export interface Finding {
  id: string
  type: string
  severity: 'high' | 'medium' | 'low'
  title: string
  evidence: string
  impact: string
  action: string
  tickets: { id: string; ticket_number: string; title: string }[]
  metric: Record<string, unknown>
}

export interface TeamMember {
  id: string
  name: string
  email: string
  role: Role
  region: string
  countries: string[]
  expertise: string[]
  availability: string
  max_workload: number
  seniority: number
  title: string
  is_active: boolean
  active_tickets: number
  resolved_7d: number
  breached_open: number
  timezone: string
  shift_start: string | null
  shift_end: string | null
  shift_now: ShiftNow | null
}

export interface DistRow {
  key: string
  label: string
  count: number
  open: number
}
export interface SeriesRow {
  date: string
  created: number
  resolved: number
  open: number
  sla_compliance: number | null
  avg_resolution_hours: number | null
}

export interface ThemeRow {
  theme: string
  count: number
  open: number
  this_week: number
  sources: Partial<Record<'TICKET' | 'CONVERSATION' | 'NOTE', number>>
  samples: { id: string; ticket_number: string; title: string; status: Status; agency: string; source: string }[]
}

export interface CSATSummary {
  average: number | null
  responses: number
  resolved: number
  response_rate: number | null
  satisfied_pct: number | null
  distribution: { rating: number; count: number }[]
  by_agent: { agent: string; avg: number; count: number }[]
  low_scores: { ticket_id: string; ticket_number: string; title: string; agency: string; rating: number; comment: string; created_at: string }[]
}

export interface MacroSuggestion {
  id: string
  title: string
  visibility: 'INTERNAL_NOTE' | 'EXTERNAL_MESSAGE'
  set_status: string
  intents: string[]
  usage_count: number
  suggested: boolean
  reason: string
  rendered: string
}

export interface Macro {
  id: string
  title: string
  body: string
  intents: string[]
  visibility: 'INTERNAL_NOTE' | 'EXTERNAL_MESSAGE'
  set_status: string
  usage_count: number
  is_active: boolean
  created_at: string
}

export interface WebhookEndpoint {
  id: string
  name: string
  url: string
  events: string[]
  is_active: boolean
  secret: string
  created_at: string
  deliveries: number
  failures: number
  last_delivery: { success: boolean; status_code: number | null; created_at: string } | null
  recent?: WebhookDeliveryRow[]
}

export interface WebhookDeliveryRow {
  id: string
  event: string
  event_id: string
  success: boolean
  status_code: number | null
  error: string
  attempts: number
  duration_ms: number | null
  created_at: string
  delivered_at: string | null
  ticket_number: string | null
  action: string | null
}

export interface PortalThread {
  conversation: { subject: string; status: string; type: string; ticket_number: string | null; tboh: string | null; checkin_date: string | null; supplier: string | null; agency: string | null }
  recipient: { name: string; email: string }
  messages: { id: string; from: string; direction: 'OUTBOUND' | 'INBOUND'; content: string; created_at: string }[]
  can_reply: boolean
}

// ---- AI -> human handoff
export interface EmailNotice {
  id: string
  kind: string
  to: string[]
  subject: string
  body: string
  delivery_status: 'SIMULATED' | 'SENT' | 'FAILED'
  delivery_label: string
  backend: string
  error: string
  created_at: string
  ticket_id: string | null
}
export interface HandoffInfo { to: string; backend: string; smtp_configured: boolean; emails: EmailNotice[] }

// ---- Cancellation & refund workflow
export type RefundStage = 'POLICY_CHECK' | 'SUPPLIER_REQUEST' | 'AWAITING_SUPPLIER' | 'REFUND_TRACKING' | 'NOTIFY_AGENCY' | 'COMPLETED'
export interface RefundCase {
  id: string
  stage: RefundStage
  stage_label: string
  currency: string
  booking_amount: string | null
  policy_outcome: string
  policy_label: string
  policy_notes: string
  penalty_amount: string | null
  expected_refund: string | null
  policy_checked_at: string | null
  cancellation_requested_at: string | null
  supplier_conversation_id: string | null
  supplier_reference: string
  supplier_confirmed_at: string | null
  refund_status: string
  refund_amount: string | null
  refund_expected_by: string | null
  refunded_at: string | null
  agency_conversation_id: string | null
  agency_notified_at: string | null
  completed_at: string | null
  created_at: string
  started_by: string | null
}
export interface RefundWorkflow {
  case: RefundCase | null
  policy_suggestion: { outcome: string; label: string; notes: string[]; hours_to_lcd: number | null }
  guardrail: string
  booking_modified: false
  steps: { code: RefundStage; label: string; state?: 'done' | 'current' | 'todo' }[]
  can_start: boolean
  supplier: string | null
  drafts?: { supplier_request: { subject: string; body: string }; agency_notice: { subject: string; body: string } }
  suggested_resolution?: string
}

// ---- RAG suggested answer
export interface RagSource {
  ticket_id: string
  ticket_number: string
  title: string
  intent: string
  status: string
  agency: string
  supplier: string | null
  resolution: string
  resolved_at: string | null
  hours_to_resolve: number | null
  score: number
  why: string[]
}
export interface SuggestedAnswer {
  answer: string
  answer_plain: string
  guidance: string[]
  stats: string
  sources: RagSource[]
  cited?: string[]
  provider: string
  model?: string
  grounded: boolean
  confidence: number
}
