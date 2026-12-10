import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Eye, ShieldAlert } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Escalation, Paginated } from '@/lib/types'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Dialog } from '@/components/ui/dialog'
import { Textarea } from '@/components/ui/input'
import { Avatar, EmptyState, ErrorState, PageHeader, SkeletonRows, Stat, Tabs } from '@/components/ui/misc'
import { PriorityBadge, SLABadge, UrgencyBadge } from '@/components/badges'
import { CheckinCell } from '@/components/TicketTable'
import { fmtRelative, humanize } from '@/lib/utils'

export default function EscalationsPage() {
  const { user } = useAuth()
  const canManage = user!.capabilities.manage_escalations
  const [tab, setTab] = useState<'open' | 'mine' | 'resolved' | 'all'>('open')
  const params = { open: { status: 'OPEN,IN_REVIEW' }, mine: { status: 'OPEN,IN_REVIEW', mine: 'true' }, resolved: { status: 'RESOLVED' }, all: {} }[tab]
  const q = useQuery({ queryKey: ['escalations', tab], queryFn: () => api.get<Paginated<Escalation>>('/escalations', { ...params, page_size: 100 }) })
  const all = useQuery({ queryKey: ['escalations', 'stats'], queryFn: () => api.get<Paginated<Escalation>>('/escalations', { page_size: 200 }) })
  const [resolving, setResolving] = useState<Escalation | null>(null)
  const qc = useQueryClient()
  const ack = useMutation({ mutationFn: (id: string) => api.post(`/escalations/${id}/acknowledge`), onSuccess: () => { qc.invalidateQueries(); toast.success('Marked in review') }, onError: (e) => toast.error(e.message) })
  const rows = all.data?.results ?? []
  return (
    <div className="space-y-4">
      <PageHeader title="Escalations" description={canManage ? 'Escalation Manager queue: review, act, and record resolutions.' : 'Escalated tickets across the organization. Managing escalations requires the Escalation Manager role.'} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Open" value={rows.filter((r) => r.status === 'OPEN').length} icon={<ShieldAlert />} tone="warning" />
        <Stat label="In review" value={rows.filter((r) => r.status === 'IN_REVIEW').length} icon={<Eye />} />
        <Stat label="Resolved" value={rows.filter((r) => r.status === 'RESOLVED').length} icon={<CheckCircle2 />} tone="success" />
        <Stat label="Critical urgency" value={rows.filter((r) => r.status !== 'RESOLVED' && r.travel_urgency === 'CRITICAL').length} tone="danger" />
      </div>
      <Tabs value={tab} onChange={setTab} items={[{ value: 'open', label: 'Active' }, ...(canManage ? [{ value: 'mine' as const, label: 'Assigned to me' }] : []), { value: 'resolved', label: 'Resolved' }, { value: 'all', label: 'All' }]} />
      <Card>
        {q.isLoading ? <SkeletonRows /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data?.results.length ? <EmptyState icon={<ShieldAlert />} title="No escalations here" description="Escalate from a ticket when travel urgency or SLA risk requires a manager." /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1000px] text-[12.5px]">
              <thead><tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-subtle">
                {['Ticket', 'Reason', 'Urgency / SLA', 'Check-in', 'Owner', 'Escalated', 'Status', ''].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {q.data.results.map((e) => (
                  <tr key={e.id} className="border-b border-border/50 align-top last:border-0 hover:bg-surface-2/40">
                    <td className="px-4 py-3">
                      <Link to={`/tickets/${e.ticket}`} className="mono text-accent hover:underline">{e.ticket_number}</Link> <PriorityBadge value={e.ticket_priority} />
                      <div className="mt-0.5 max-w-[260px] truncate">{e.ticket_title}</div>
                      <div className="text-[11px] text-subtle">{e.agency_name}</div>
                    </td>
                    <td className="px-4 py-3"><Badge tone="violet">{e.reason_label}</Badge>{e.details && <div className="mt-1 max-w-[200px] text-[11.5px] text-muted">{e.details}</div>}</td>
                    <td className="space-y-1 px-4 py-3"><UrgencyBadge value={e.travel_urgency} /><div><SLABadge value={e.sla_status} /></div></td>
                    <td className="px-4 py-3"><CheckinCell value={e.checkin_date} /></td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5"><Avatar name={e.current_owner?.name} size="sm" />{e.current_owner?.name ?? '—'}</div>
                      <div className="mt-0.5 text-[11px] text-subtle">Manager: {e.assigned_manager?.name}<br />From: {e.previous_owner?.name ?? '—'}</div>
                    </td>
                    <td className="px-4 py-3 text-muted">{fmtRelative(e.created_at)}<div className="text-[11px] text-subtle">by {e.escalated_by?.name}</div></td>
                    <td className="px-4 py-3"><Badge tone={e.status === 'RESOLVED' ? 'success' : e.status === 'IN_REVIEW' ? 'accent' : 'warning'}>{humanize(e.status)}</Badge>
                      {e.resolution_notes && <div className="mt-1 max-w-[180px] text-[11px] text-muted">{e.resolution_notes}</div>}</td>
                    <td className="px-4 py-3">
                      {canManage && e.status !== 'RESOLVED' && (
                        <div className="flex justify-end gap-1.5">
                          {e.status === 'OPEN' && <Button size="sm" onClick={() => ack.mutate(e.id)}>Review</Button>}
                          <Button size="sm" variant="primary" onClick={() => setResolving(e)}>Resolve</Button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <ResolveEscalationDialog esc={resolving} onClose={() => setResolving(null)} />
    </div>
  )
}

function ResolveEscalationDialog({ esc, onClose }: { esc: Escalation | null; onClose: () => void }) {
  const qc = useQueryClient()
  const [notes, setNotes] = useState('')
  const [outcome, setOutcome] = useState<'resolve' | 'return' | 'keep'>('resolve')
  const m = useMutation({
    mutationFn: () => api.post(`/escalations/${esc!.id}/resolve`, { resolution_notes: notes, resolve_ticket: outcome === 'resolve', return_to_previous_owner: outcome === 'return' }),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Escalation resolved'); setNotes(''); onClose() },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Dialog open={!!esc} onOpenChange={(v) => !v && onClose()} title={`Resolve escalation · ${esc?.ticket_number ?? ''}`} description="Outcome and notes are recorded on the ticket timeline and audit log."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={notes.trim().length < 3} loading={m.isPending} onClick={() => m.mutate()}>Resolve escalation</Button></>}>
      <div className="space-y-3">
        <div className="grid gap-1.5">
          {([['resolve', 'Resolve the ticket too'], ['return', `Return ticket to ${esc?.previous_owner?.name ?? 'previous owner'} (status OPEN)`], ['keep', 'De-escalate, keep ownership with me (status OPEN)']] as const).map(([v, l]) => (
            <label key={v} className="flex cursor-pointer items-center gap-2 rounded-lg border border-border px-3 py-2 text-[12.5px] has-[:checked]:border-accent/50 has-[:checked]:bg-accent/5">
              <input type="radio" name="outcome" className="accent-[#4F8CFF]" checked={outcome === v} onChange={() => setOutcome(v)} />{l}
            </label>
          ))}
        </div>
        <Textarea aria-label="Resolution notes" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was done? e.g. Supplier account manager confirmed reservation; confirmation number shared." />
      </div>
    </Dialog>
  )
}
