import { Badge, type Tone } from './ui/badge'
import { intentLabel } from '@/lib/constants'
import { humanize } from '@/lib/utils'

const PRIORITY_TONE: Record<string, Tone> = { LOW: 'neutral', MEDIUM: 'accent', HIGH: 'warning', CRITICAL: 'danger' }
const STATUS_TONE: Record<string, Tone> = { NEW: 'cyan', OPEN: 'accent', PENDING: 'neutral', ESCALATED: 'violet', RESOLVED: 'success', CLOSED: 'neutral' }
const SLA_TONE: Record<string, Tone> = { ON_TRACK: 'success', AT_RISK: 'warning', BREACHED: 'danger', PAUSED: 'neutral', RESOLVED: 'neutral' }
const URGENCY_TONE: Record<string, Tone> = { NORMAL: 'neutral', MEDIUM: 'accent', HIGH: 'warning', CRITICAL: 'danger' }

export const PriorityBadge = ({ value }: { value: string }) => (
  <Badge tone={PRIORITY_TONE[value] ?? 'neutral'}>
    <span className="flex items-end gap-[1.5px]" aria-hidden>
      {[1, 2, 3, 4].map((b) => (
        <span key={b} className="w-[2px] rounded-sm bg-current" style={{ height: 3 + b * 1.6, opacity: b <= ({ LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4 } as Record<string, number>)[value] ? 1 : 0.25 }} />
      ))}
    </span>
    {humanize(value)}
  </Badge>
)
export const StatusBadge = ({ value }: { value: string }) => <Badge tone={STATUS_TONE[value] ?? 'neutral'} dot>{humanize(value)}</Badge>
export const SLABadge = ({ value }: { value?: string | null }) => (value ? <Badge tone={SLA_TONE[value] ?? 'neutral'}>{humanize(value)}</Badge> : <span className="text-subtle">—</span>)
export const UrgencyBadge = ({ value }: { value?: string | null }) =>
  value && value !== 'NORMAL' ? <Badge tone={URGENCY_TONE[value]}>{humanize(value)} urgency</Badge> : <Badge tone="neutral">Normal</Badge>
export const IntentBadge = ({ value }: { value: string }) => <Badge tone="neutral" className="text-fg/80">{intentLabel(value)}</Badge>
export const AvailabilityDot = ({ value }: { value: string }) => {
  const c = { AVAILABLE: 'bg-success', BUSY: 'bg-warning', AWAY: 'bg-subtle', OFFLINE: 'bg-danger/70' }[value] ?? 'bg-subtle'
  return <span className={`inline-block size-2 rounded-full ${c}`} title={humanize(value)} />
}
