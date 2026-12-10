export const INTENTS: { value: string; label: string; category: string }[] = [
  { value: 'REFUND_DELAY', label: 'Refund delay', category: 'PAYMENT' },
  { value: 'CANCELLATION_REQUEST', label: 'Cancellation request', category: 'CANCELLATION' },
  { value: 'BOOKING_MODIFICATION', label: 'Booking modification', category: 'BOOKING' },
  { value: 'BOOKING_CONFIRMATION', label: 'Confirmation pending', category: 'BOOKING' },
  { value: 'CHECKIN_ISSUE', label: 'Check-in issue', category: 'BOOKING' },
  { value: 'OVERBOOKING', label: 'Supplier overbooking', category: 'SUPPLIER' },
  { value: 'RATE_DISCREPANCY', label: 'Rate discrepancy', category: 'PAYMENT' },
  { value: 'PAYMENT_FAILURE', label: 'Payment failure', category: 'PAYMENT' },
  { value: 'INVOICE_QUERY', label: 'Invoice query', category: 'ACCOUNT' },
  { value: 'TECHNICAL_ISSUE', label: 'Technical / API issue', category: 'TECHNICAL' },
  { value: 'GENERAL_INQUIRY', label: 'General inquiry', category: 'ACCOUNT' },
]
export const intentLabel = (v?: string | null) => INTENTS.find((i) => i.value === v)?.label ?? (v ? v.replace(/_/g, ' ').toLowerCase() : '—')
export const CATEGORIES = ['BOOKING', 'PAYMENT', 'CANCELLATION', 'SUPPLIER', 'TECHNICAL', 'ACCOUNT']
export const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const
export const STATUSES = ['NEW', 'OPEN', 'PENDING', 'ESCALATED', 'RESOLVED', 'CLOSED'] as const
export const SLA_STATES = ['ON_TRACK', 'AT_RISK', 'BREACHED', 'PAUSED', 'RESOLVED'] as const
export const ESCALATION_REASONS = [
  { value: 'UPCOMING_CHECKIN', label: 'Upcoming check-in' },
  { value: 'UPCOMING_LCD', label: 'Upcoming LCD' },
  { value: 'SLA_BREACH', label: 'SLA breach' },
  { value: 'REPEATED_COMPLAINT', label: 'Repeated unresolved complaint' },
  { value: 'SUPPLIER_FAILURE', label: 'Supplier failure' },
  { value: 'HIGH_BUSINESS_IMPACT', label: 'High business impact' },
]
export const ROLE_LABEL: Record<string, string> = {
  AGENCY: 'Agency',
  AGENT: 'Operations Agent',
  ESCALATION_MANAGER: 'Escalation Manager',
  LEAD: 'Operations Lead',
}
export const REGIONS = ['South Asia', 'Middle East', 'Europe', 'Southeast Asia']
