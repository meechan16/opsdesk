import { Link, useNavigate } from 'react-router-dom'
import { CalendarClock, Sparkles } from 'lucide-react'
import type { TicketListItem } from '@/lib/types'
import { fmtHours, fmtRelative, hoursUntil, cn } from '@/lib/utils'
import { intentLabel } from '@/lib/constants'
import { PriorityBadge, SLABadge, StatusBadge } from './badges'
import { Avatar } from './ui/misc'

export function CheckinCell({ value }: { value: string | null }) {
  const h = hoursUntil(value)
  if (h === null) return <span className="text-subtle">—</span>
  const tone = h < 0 ? 'text-subtle' : h <= 6 ? 'text-danger' : h <= 24 ? 'text-warning' : 'text-muted'
  return (
    <span className={cn('inline-flex items-center gap-1 tabular-nums', tone)} title={value ?? ''}>
      <CalendarClock className="size-3.5" />
      {h < 0 ? `${fmtHours(-h)} ago` : `in ${fmtHours(h)}`}
    </span>
  )
}

export function TicketTable({ tickets, compact, columns }: { tickets: TicketListItem[]; compact?: boolean; columns?: ('agency' | 'intent' | 'checkin' | 'sla' | 'agent' | 'created' | 'status')[] }) {
  const nav = useNavigate()
  const cols = columns ?? ['agency', 'intent', 'status', 'checkin', 'sla', 'agent', 'created']
  const has = (c: (typeof cols)[number]) => cols.includes(c)
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-[12.5px]">
        <thead>
          <tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-subtle">
            <th className="px-4 py-2.5 font-medium">Ticket</th>
            {has('agency') && <th className="px-3 py-2.5 font-medium">Agency</th>}
            {has('intent') && <th className="px-3 py-2.5 font-medium">Intent</th>}
            <th className="px-3 py-2.5 font-medium">Priority</th>
            {has('status') && <th className="px-3 py-2.5 font-medium">Status</th>}
            {has('checkin') && <th className="px-3 py-2.5 font-medium">Check-in</th>}
            {has('sla') && <th className="px-3 py-2.5 font-medium">SLA</th>}
            {has('agent') && <th className="px-3 py-2.5 font-medium">Assignee</th>}
            {has('created') && <th className="px-3 py-2.5 font-medium">Created</th>}
          </tr>
        </thead>
        <tbody>
          {tickets.map((t) => (
            <tr key={t.id} onClick={() => nav(`/tickets/${t.id}`)} className="cursor-pointer border-b border-border/50 transition-colors last:border-0 hover:bg-surface-2/60">
              <td className={cn('px-4', compact ? 'py-2' : 'py-2.5')}>
                <div className="flex items-center gap-2">
                  <Link to={`/tickets/${t.id}`} onClick={(e) => e.stopPropagation()} className="mono text-accent hover:underline">{t.ticket_number}</Link>
                  <span className="mono text-subtle">{t.tboh}</span>
                  {t.classification_status === 'NEEDS_REVIEW' && <span title="AI classification needs review"><Sparkles className="size-3.5 text-warning" /></span>}
                </div>
                <div className="mt-0.5 max-w-[340px] truncate text-fg/90">{t.title}</div>
                {t.match_reasons && t.match_reasons.length > 0 && (
                  <div className="mt-1 flex max-w-[380px] flex-wrap items-center gap-1 text-[10.5px] text-subtle" title="Why this matched your search">
                    <Sparkles className="size-3 text-accent" />
                    {t.match_reasons.map((r) => <span key={r} className="rounded bg-surface-3/70 px-1">{r}</span>)}
                  </div>
                )}
              </td>
              {has('agency') && <td className="px-3 text-muted">{t.agency_name}</td>}
              {has('intent') && <td className="px-3 text-muted">{intentLabel(t.intent)}</td>}
              <td className="px-3"><PriorityBadge value={t.priority} /></td>
              {has('status') && <td className="px-3"><StatusBadge value={t.status} /></td>}
              {has('checkin') && <td className="px-3"><CheckinCell value={t.checkin_date} /></td>}
              {has('sla') && <td className="px-3"><SLABadge value={t.sla_status} /></td>}
              {has('agent') && (
                <td className="px-3">
                  {t.assigned_agent ? (
                    <span className="flex items-center gap-1.5 text-muted"><Avatar name={t.assigned_agent.name} size="sm" />{t.assigned_agent.name}</span>
                  ) : <span className="text-warning/90">Unassigned</span>}
                </td>
              )}
              {has('created') && <td className="whitespace-nowrap px-3 text-subtle">{fmtRelative(t.created_at)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
