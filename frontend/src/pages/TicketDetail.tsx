import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, Archive, ArrowLeft, BookOpenCheck, Bot, Bug, CircleDollarSign, Mail, CalendarClock, CheckCircle2, ChevronRight, Clock, ExternalLink, GitBranch, Link2, Lock, MessageSquare, MessagesSquare, Route, Send,
  ShieldAlert, Sparkles, Star, Tags, Timer, UserCheck, UserMinus, Users, Wand2,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency, Conversation, Intelligence, MacroSuggestion, Paginated, RelatedTicket, Status, TicketDetail, TicketListItem, TimelineItem, RoutingCandidate } from '@/lib/types'
import { ESCALATION_REASONS, INTENTS, PRIORITIES, intentLabel, CATEGORIES } from '@/lib/constants'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Avatar, EmptyState, ErrorState, Skeleton, SkeletonRows, Tabs } from '@/components/ui/misc'
import { IntentBadge, PriorityBadge, SLABadge, StatusBadge, UrgencyBadge, AvailabilityDot } from '@/components/badges'
import { NewConversationDialog } from '@/components/SupplierConversationDialog'
import { HandoffBanner } from '@/components/assist/HandoffBanner'
import { RefundWorkflowCard } from '@/components/assist/RefundWorkflowCard'
import { INSERT_REPLY_EVENT, SuggestedAnswerCard } from '@/components/assist/SuggestedAnswerCard'
import { cn, fmtDateTime, fmtHours, fmtRelative, hoursUntil, humanize } from '@/lib/utils'

export default function TicketDetailPage() {
  const { id = '' } = useParams()
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const q = useQuery({ queryKey: ['ticket', id], queryFn: () => api.get<TicketDetail>(`/tickets/${id}`) })
  if (q.isLoading) return <div className="grid gap-4 xl:grid-cols-[320px_1fr_360px]"><Skeleton className="h-[520px]" /><Skeleton className="h-[520px]" /><Skeleton className="h-[520px]" /></div>
  if (q.isError) return <Card><ErrorState error={q.error} onRetry={() => q.refetch()} /></Card>
  const t = q.data!
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
        <Link to="/tickets" className="flex items-center gap-1 hover:text-fg"><ArrowLeft className="size-3.5" /> Tickets</Link>
        <ChevronRight className="size-3.5 text-subtle" />
        <span className="mono text-fg">{t.ticket_number}</span>
      </div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-[19px] font-semibold leading-snug tracking-tight">{t.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <StatusBadge value={t.status} />
            <PriorityBadge value={t.priority} />
            <IntentBadge value={t.intent} />
            {t.sla && <SLABadge value={t.sla.sla_status} />}
            {t.sla && t.sla.travel_urgency !== 'NORMAL' && <UrgencyBadge value={t.sla.travel_urgency} />}
            {t.classification_status === 'NEEDS_REVIEW' && <Badge tone="warning"><Sparkles className="size-3" /> Classification needs review</Badge>}
            {t.archived_at && <Badge><Archive className="size-3" /> Archived {fmtDateTime(t.archived_at)}</Badge>}
          </div>
        </div>
        {staff && <ActionBar t={t} />}
      </div>
      {t.open_escalation && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-violet/30 bg-violet/8 px-4 py-2.5 text-[12.5px]">
          <ShieldAlert className="size-4 text-violet" />
          <span>Escalated to <b>{t.open_escalation.assigned_manager?.name}</b> · {t.open_escalation.reason_label}{t.open_escalation.details ? ` — ${t.open_escalation.details}` : ''}</span>
          <span className="text-muted">Previous owner: {t.open_escalation.previous_owner?.name ?? '—'} · {fmtRelative(t.open_escalation.created_at)}</span>
          <Badge tone="violet" className="ml-auto">{humanize(t.open_escalation.status)}</Badge>
        </div>
      )}
      <div className={cn('grid gap-4', staff ? 'xl:grid-cols-[300px_minmax(0,1fr)_370px] lg:grid-cols-[300px_minmax(0,1fr)]' : 'lg:grid-cols-[300px_minmax(0,1fr)]')}>
        <InfoColumn t={t} />
        <div className="min-w-0 space-y-4">
          {staff && <HandoffBanner t={t} />}
          {staff && (t.context_summary || t.ai_summary) && (
            <Card className="border-cyan/20 bg-gradient-to-br from-cyan/[0.06] to-transparent">
              <CardBody className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11.5px] font-medium uppercase tracking-wide text-cyan"><Sparkles className="size-3.5" /> Context brief · from database records</div>
                <p className="text-[13px] leading-relaxed text-fg/90" data-testid="context-summary">{t.context_summary || t.ai_summary}</p>
              </CardBody>
            </Card>
          )}
          {staff && <RefundWorkflowCard t={t} />}
          <CSATCard t={t} />
          <ConversationsCard t={t} />
          <TimelineCard t={t} />
        </div>
        {staff && <IntelligencePanel t={t} />}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ actions
function useTicketMutation<TVars>(fn: (v: TVars) => Promise<unknown>, success: string, onDone?: () => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => { qc.invalidateQueries(); toast.success(success); onDone?.() },
    onError: (e) => toast.error(e.message),
  })
}

function ActionBar({ t }: { t: TicketDetail }) {
  const [dlg, setDlg] = useState<null | 'assign' | 'escalate' | 'resolve' | 'link' | 'conv' | 'unassign'>(null)
  const active = !['RESOLVED', 'CLOSED'].includes(t.status)
  const statusMut = useTicketMutation((s: Status) => api.patch(`/tickets/${t.id}`, { status: s }), 'Status updated')
  const closeMut = useTicketMutation(() => api.post(`/tickets/${t.id}/close`), 'Ticket closed')
  const transitions = t.allowed_transitions.filter((s) => !['ESCALATED', 'RESOLVED', 'CLOSED'].includes(s))
  return (
    <div className="flex flex-wrap items-center gap-2">
      {transitions.length > 0 && (
        <Select aria-label="Change status" className="h-8.5 w-[150px]" value="" onChange={(e) => e.target.value && statusMut.mutate(e.target.value as Status)} disabled={statusMut.isPending}>
          <option value="">Move to…</option>
          {transitions.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </Select>
      )}
      {active && <Button onClick={() => setDlg('assign')}><UserCheck /> {t.assigned_agent ? 'Reassign' : 'Assign'}</Button>}
      {active && t.assigned_agent && <Button variant="ghost" onClick={() => setDlg('unassign')} title="Return to the triage queue"><UserMinus /> Unassign</Button>}
      {active && <Button onClick={() => setDlg('conv')}><MessagesSquare /> Contact supplier</Button>}
      {active && t.status !== 'ESCALATED' && <Button variant="warning" onClick={() => setDlg('escalate')}><ShieldAlert /> Escalate</Button>}
      {active && <Button variant="primary" onClick={() => setDlg('resolve')}><CheckCircle2 /> Resolve</Button>}
      {t.status === 'RESOLVED' && <Button loading={closeMut.isPending} onClick={() => closeMut.mutate(undefined)}>Close ticket</Button>}
      <AssignDialog t={t} open={dlg === 'assign'} onOpenChange={(v) => setDlg(v ? 'assign' : null)} />
      <EscalateDialog t={t} open={dlg === 'escalate'} onOpenChange={(v) => setDlg(v ? 'escalate' : null)} />
      <ResolveDialog t={t} open={dlg === 'resolve'} onOpenChange={(v) => setDlg(v ? 'resolve' : null)} />
      <UnassignDialog t={t} open={dlg === 'unassign'} onOpenChange={(v) => setDlg(v ? 'unassign' : null)} />
      <NewConversationDialog ticket={t} open={dlg === 'conv'} onOpenChange={(v) => setDlg(v ? 'conv' : null)} onCreated={() => {}} />
    </div>
  )
}

function ScoreBreakdown({ c }: { c: RoutingCandidate }) {
  return (
    <div className="mt-1.5 flex flex-wrap gap-1">
      {Object.entries(c.breakdown).map(([k, v]) => (
        <span key={k} className={cn('rounded px-1.5 py-0.5 text-[10.5px] tabular-nums', v < 0 ? 'bg-danger/10 text-danger' : v > 0 ? 'bg-surface-3 text-muted' : 'bg-bg/50 text-subtle')}>
          {k.replace('_', ' ')} {v > 0 ? '+' : ''}{v}
        </span>
      ))}
    </div>
  )
}

function AssignDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const rec = useQuery({ queryKey: ['routing', t.id], queryFn: () => api.post<Intelligence['routing']>('/routing/recommend', { ticket_id: t.id }), enabled: open })
  const [agent, setAgent] = useState('')
  const [reason, setReason] = useState('')
  const mut = useTicketMutation(
    () => (agent ? api.post(`/tickets/${t.id}/reassign`, { agent_id: agent, reason }) : api.post(`/tickets/${t.id}/assign`, {})),
    agent ? 'Ticket transferred' : 'Assigned by routing engine',
    () => onOpenChange(false),
  )
  return (
    <Dialog open={open} onOpenChange={(v) => { onOpenChange(v); if (!v) { setAgent(''); setReason('') } }} className="w-[min(680px,96vw)]"
      title={t.assigned_agent ? 'Reassign / transfer ticket' : 'Assign ticket'}
      description="The deterministic routing engine scores eligible agents on region, country, availability, expertise, priority fit, shift hours and workload. Conversation recipients stay unchanged on transfer."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={mut.isPending} disabled={!rec.data?.recommended && !agent} onClick={() => mut.mutate(undefined)}>{agent ? 'Transfer to selected agent' : 'Assign recommended agent'}</Button></>}>
      {rec.isLoading && <SkeletonRows rows={4} className="p-0" />}
      {rec.data && (
        <div className="space-y-2">
          {rec.data.candidates.map((c, i) => {
            const isCurrent = c.agent_id === t.assigned_agent?.id
            return (
              <label key={c.agent_id} className={cn('flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 text-[12.5px]', !c.eligible ? 'cursor-not-allowed border-border/60 opacity-55' : agent === c.agent_id ? 'border-accent/60 bg-accent/5' : 'border-border hover:border-border-strong')}>
                <input type="radio" name="agent" disabled={!c.eligible || isCurrent} checked={agent === c.agent_id} onChange={() => setAgent(c.agent_id)} className="mt-1 accent-[#2D7FE0]" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Avatar name={c.name} size="sm" />
                    <span className="font-medium">{c.name}</span>
                    <AvailabilityDot value={c.availability} />
                    <span className="text-subtle">{c.region} · {c.current_workload}/{c.max_workload}</span>
                    {i === 0 && c.eligible && <Badge tone="success">Recommended</Badge>}
                    {isCurrent && <Badge tone="accent">Current owner</Badge>}
                    {c.eligible && <span className="ml-auto font-semibold tabular-nums">{c.score}</span>}
                  </div>
                  {c.eligible ? <ScoreBreakdown c={c} /> : <p className="mt-1 text-[11.5px] text-danger">{c.exclusion}</p>}
                </div>
              </label>
            )
          })}
          {agent && <Field label="Reason for manual transfer" htmlFor="as-reason"><Input id="as-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Shift handover" /></Field>}
        </div>
      )}
    </Dialog>
  )
}

function EscalateDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const rec = useQuery({ queryKey: ['esc-rec', t.id], queryFn: () => api.get<Intelligence['escalation']>(`/tickets/${t.id}/escalation-recommendation`), enabled: open })
  const [reason, setReason] = useState('')
  const [details, setDetails] = useState('')
  const r = reason || rec.data?.reason || ''
  const mut = useTicketMutation(() => api.post('/escalations', { ticket_id: t.id, reason: r, details }), 'Escalated to manager', () => onOpenChange(false))
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Escalate ticket" description="Ownership moves to the Escalation Manager queue. This is recorded on the timeline and in the audit log."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="warning" disabled={!r} loading={mut.isPending} onClick={() => mut.mutate(undefined)}><ShieldAlert /> Confirm escalation</Button></>}>
      {rec.isLoading ? <SkeletonRows rows={3} className="p-0" /> : rec.data && (
        <div className="space-y-4">
          <div className={cn('rounded-lg border px-3 py-2.5 text-[12.5px]', rec.data.recommended ? 'border-warning/30 bg-warning/5' : 'border-border bg-bg/40')}>
            <div className="flex items-center gap-1.5 font-medium">{rec.data.recommended ? <AlertTriangle className="size-4 text-warning" /> : <Bot className="size-4 text-muted" />}{rec.data.recommended ? 'Escalation recommended' : 'Escalation not required by SLA rules'}</div>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">{rec.data.explanation.map((e) => <li key={e}>{e}</li>)}</ul>
          </div>
          <Field label="Escalation reason (required)" htmlFor="es-reason">
            <Select id="es-reason" value={r} onChange={(e) => setReason(e.target.value)}>
              <option value="">Select reason…</option>
              {ESCALATION_REASONS.map((x) => <option key={x.value} value={x.value}>{x.label}{x.value === rec.data!.reason ? ' (recommended)' : ''}</option>)}
            </Select>
          </Field>
          <Field label="Details" htmlFor="es-details"><Textarea id="es-details" value={details} onChange={(e) => setDetails(e.target.value)} placeholder="What does the manager need to know?" /></Field>
          <div className="flex items-center gap-2 text-[12.5px] text-muted"><Users className="size-4" /> Will be assigned to <b className="text-fg">{rec.data.manager?.name ?? 'no manager available'}</b>{rec.data.manager && ` (${rec.data.manager.region}, lowest open escalation load)`}</div>
        </div>
      )}
    </Dialog>
  )
}

function UnassignDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [reason, setReason] = useState('')
  const mut = useTicketMutation(() => api.post(`/tickets/${t.id}/unassign`, { reason }), 'Returned to triage', () => { onOpenChange(false); setReason('') })
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Unassign ${t.ticket_number}`} description={`${t.assigned_agent?.name} will no longer own this ticket. It goes back to the triage (unassigned) queue; conversation recipients are unchanged.`}
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="warning" loading={mut.isPending} onClick={() => mut.mutate(undefined)}><UserMinus /> Unassign</Button></>}>
      <Field label="Reason (shown on the timeline)" htmlFor="un-r"><Input id="un-r" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Wrong region, needs re-routing" /></Field>
    </Dialog>
  )
}

function ResolveDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [summary, setSummary] = useState('')
  const mut = useTicketMutation(() => api.post(`/tickets/${t.id}/resolve`, { resolution_summary: summary }), 'Ticket resolved', () => onOpenChange(false))
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Resolve ${t.ticket_number}`} description="The resolution summary is stored and reused as context for future related tickets."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={summary.trim().length < 5} loading={mut.isPending} onClick={() => mut.mutate(undefined)}>Resolve ticket</Button></>}>
      <Field label="Resolution summary" htmlFor="rs-sum"><Textarea id="rs-sum" value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="e.g. Supplier confirmed refund processed; credited to agency wallet." /></Field>
    </Dialog>
  )
}

// ------------------------------------------------------------------ left column
function InfoColumn({ t }: { t: TicketDetail }) {
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const [edit, setEdit] = useState(false)
  const h = hoursUntil(t.checkin_date)
  const l = hoursUntil(t.lcd)
  const row = (label: string, value: React.ReactNode) => (
    <div className="flex items-start justify-between gap-3 py-1.5 text-[12.5px]"><span className="text-subtle">{label}</span><span className="text-right text-fg/90">{value}</span></div>
  )
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Ticket information" action={staff && <Button size="sm" variant="ghost" onClick={() => setEdit(true)}>Edit</Button>} />
        <CardBody className="divide-y divide-border/50 py-2">
          {row('Ticket ID', <span className="mono">{t.ticket_number}</span>)}
          {row('TBOH', <Link to={`/tickets?tboh=${t.tboh}`} className="mono text-accent hover:underline" title="Open the linked-case view">{t.tboh}</Link>)}
          {row('Agency', staff ? <Link to={`/agencies/${t.agency}`} className="text-accent hover:underline">{t.agency_name}</Link> : t.agency_name)}
          {row('Region', `${t.agency_region} · ${t.agency_country}`)}
          {row('Supplier', t.supplier_name ?? '—')}
          {row('Category', humanize(t.category))}
          {row('Intent', intentLabel(t.intent))}
          {t.classification_confidence != null && row('AI confidence', <span className={t.classification_confidence < 0.6 ? 'text-warning' : ''}>{Math.round(t.classification_confidence * 100)}% · {humanize(t.classification_status)}</span>)}
          {row('Assignee', t.assigned_agent ? <span className="inline-flex items-center gap-1.5"><Avatar name={t.assigned_agent.name} size="sm" />{t.assigned_agent.name}</span> : <span className="text-warning">Unassigned</span>)}
          {row('Created', `${fmtDateTime(t.created_at)} · ${t.created_by?.name ?? ''}`)}
          {t.resolved_at && row('Resolved', fmtDateTime(t.resolved_at))}
          {staff && row('Product / bug', t.product_link
            ? <a href={t.product_link} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-accent hover:underline"><Bug className="size-3.5" />{t.product_link.replace(/^https?:\/\//, '').slice(0, 32)}<ExternalLink className="size-3" /></a>
            : (t.intent === 'TECHNICAL_ISSUE' || t.themes?.some((x) => x.theme === 'API / integration error' || x.theme === 'Inventory / availability sync'))
              ? <button onClick={() => setEdit(true)} className="text-warning hover:underline">Suggested: link a bug</button>
              : <span className="text-subtle">—</span>)}
        </CardBody>
      </Card>
      {staff && t.themes?.length > 0 && (
        <Card>
          <CardHeader title="Themes" icon={<Tags />} subtitle="Mined from the ticket, its conversations and notes" />
          <CardBody className="flex flex-wrap gap-1.5">
            {t.themes.map((x) => <Badge key={x.theme} tone={x.source === 'CONVERSATION' ? 'cyan' : x.source === 'NOTE' ? 'warning' : 'neutral'} title={`Found in: ${humanize(x.source)}`}>{x.theme}{x.source !== 'TICKET' && <span className="text-[10px] opacity-70"> · {humanize(x.source)}</span>}</Badge>)}
          </CardBody>
        </Card>
      )}
      <Card>
        <CardHeader title="Travel" icon={<CalendarClock />} />
        <CardBody className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <div className={cn('rounded-lg border px-3 py-2', h !== null && h >= 0 && h <= 24 ? 'border-warning/40 bg-warning/5' : 'border-border bg-bg/40')}>
              <div className="label">Check-in</div>
              <div className="mt-1 text-[13px] font-medium">{fmtDateTime(t.checkin_date)}</div>
              <div className={cn('text-[11.5px]', h !== null && h >= 0 && h <= 24 ? 'text-warning' : 'text-muted')}>{h === null ? 'Not provided' : h < 0 ? `${fmtHours(-h)} ago` : `in ${fmtHours(h)}`}</div>
            </div>
            <div className={cn('rounded-lg border px-3 py-2', l !== null && l < 12 ? 'border-danger/30 bg-danger/5' : 'border-border bg-bg/40')}>
              <div className="label">LCD</div>
              <div className="mt-1 text-[13px] font-medium">{fmtDateTime(t.lcd)}</div>
              <div className={cn('text-[11.5px]', l !== null && l < 0 ? 'text-danger' : 'text-muted')}>{l === null ? 'Not provided' : l < 0 ? `passed ${fmtHours(-l)} ago` : `in ${fmtHours(l)}`}</div>
            </div>
          </div>
        </CardBody>
      </Card>
      {t.sla && (
        <Card>
          <CardHeader title="SLA" icon={<Timer />} action={<SLABadge value={t.sla.sla_status} />} />
          <CardBody className="space-y-2.5 text-[12.5px]">
            <div className="flex items-center justify-between"><span className="text-subtle">Risk score</span><span className="font-semibold tabular-nums">{t.sla.risk_score}/100</span></div>
            <div className="h-1.5 overflow-hidden rounded-full bg-surface-3/60"><div className="h-full rounded-full" style={{ width: `${t.sla.risk_score}%`, background: t.sla.risk_score > 80 ? '#E04452' : t.sla.risk_score > 50 ? '#F29A1F' : '#1E9E63' }} /></div>
            <div className="flex justify-between"><span className="text-subtle">First response by</span><span>{fmtDateTime(t.sla.response_deadline)} {t.sla.response_met === true ? '✓' : t.sla.response_met === false ? <span className="text-danger">missed</span> : ''}</span></div>
            <div className="flex justify-between"><span className="text-subtle">Resolution by</span><span>{fmtDateTime(t.sla.resolution_deadline)}</span></div>
            <div className="flex justify-between"><span className="text-subtle">Travel urgency</span><UrgencyBadge value={t.sla.travel_urgency} /></div>
          </CardBody>
        </Card>
      )}
      <Card>
        <CardHeader title="Description" />
        <CardBody><p className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-fg/85">{t.description}</p>
          {t.resolution_summary && <div className="mt-3 rounded-lg border border-success/25 bg-success/5 p-2.5 text-[12px]"><b className="text-success">Resolution:</b> {t.resolution_summary}</div>}
        </CardBody>
      </Card>
      {staff && <EditDialog t={t} open={edit} onOpenChange={setEdit} />}
    </div>
  )
}

function EditDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [v, setV] = useState({ priority: t.priority, intent: t.intent, category: t.category, tboh: t.tboh, product_link: t.product_link ?? '' })
  const mut = useTicketMutation(() => api.patch(`/tickets/${t.id}`, v), 'Ticket updated', () => onOpenChange(false))
  return (
    <Dialog open={open} onOpenChange={(o) => { onOpenChange(o); if (o) setV({ priority: t.priority, intent: t.intent, category: t.category, tboh: t.tboh, product_link: t.product_link ?? '' }) }} title="Edit ticket" description="Changes are recorded in the audit log. Manual classification overrides AI."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" loading={mut.isPending} onClick={() => mut.mutate(undefined)}>Save changes</Button></>}>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Priority" htmlFor="ed-p"><Select id="ed-p" value={v.priority} onChange={(e) => setV({ ...v, priority: e.target.value as typeof v.priority })}>{PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}</Select></Field>
        <Field label="Category" htmlFor="ed-c"><Select id="ed-c" value={v.category} onChange={(e) => setV({ ...v, category: e.target.value })}>{CATEGORIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}</Select></Field>
        <Field label="Intent" htmlFor="ed-i"><Select id="ed-i" value={v.intent} onChange={(e) => setV({ ...v, intent: e.target.value })}>{INTENTS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</Select></Field>
        <Field label="TBOH" htmlFor="ed-t"><Input id="ed-t" className="mono" value={v.tboh} onChange={(e) => setV({ ...v, tboh: e.target.value.toUpperCase() })} /></Field>
        <div className="col-span-2"><Field label="Product backlog / bug link (optional)" htmlFor="ed-pl"><Input id="ed-pl" type="url" placeholder="https://tracker.example.com/TBO/API-142" value={v.product_link} onChange={(e) => setV({ ...v, product_link: e.target.value })} /></Field></div>
      </div>
    </Dialog>
  )
}

// ------------------------------------------------------------------ center
const EVENT_ICON: Record<string, React.ReactNode> = {
  ticket_created: <Sparkles />, ai_classifier: <Bot />, ai_context: <Bot />, ticket_assigned: <UserCheck />, ticket_reassigned: <Route />,
  status_changed: <GitBranch />, ticket_resolved: <CheckCircle2 />, ticket_closed: <CheckCircle2 />, escalation_triggered: <ShieldAlert />,
  escalation_resolved: <CheckCircle2 />, escalation_acknowledged: <ShieldAlert />, internal_note: <Lock />, external_message: <MessageSquare />,
  conversation_created: <MessagesSquare />, message_sent: <Send />, message_received: <MessageSquare />, priority_changed: <AlertTriangle />, ticket_linked: <Link2 />,
  recipient_added: <Users />, recipient_removed: <Users />, routing_no_candidate: <AlertTriangle />, ticket_unassigned: <UserMinus />,
  csat_submitted: <Star />, macro_used: <Wand2 />, ai_handoff: <Mail />, ai_rag_answer: <BookOpenCheck />,
  refund_started: <CircleDollarSign />, refund_policy_checked: <CircleDollarSign />, refund_cancellation_requested: <Send />,
  refund_supplier_confirmed: <CheckCircle2 />, refund_status_updated: <CircleDollarSign />, refund_agency_notified: <MessageSquare />,
}
const EVENT_TONE: Record<string, string> = {
  ai_classifier: 'text-cyan border-cyan/30 bg-cyan/10', ai_context: 'text-cyan border-cyan/30 bg-cyan/10', escalation_triggered: 'text-violet border-violet/30 bg-violet/10',
  ticket_resolved: 'text-success border-success/30 bg-success/10', escalation_resolved: 'text-success border-success/30 bg-success/10', internal_note: 'text-warning border-warning/30 bg-warning/10',
  priority_changed: 'text-warning border-warning/30 bg-warning/10', routing_no_candidate: 'text-danger border-danger/30 bg-danger/10',
  ticket_unassigned: 'text-warning border-warning/30 bg-warning/10', csat_submitted: 'text-success border-success/30 bg-success/10',
  ai_handoff: 'text-orange border-orange/30 bg-orange/10', ai_rag_answer: 'text-cyan border-cyan/30 bg-cyan/10',
  refund_started: 'text-accent border-accent/30 bg-accent/10', refund_policy_checked: 'text-accent border-accent/30 bg-accent/10',
  refund_cancellation_requested: 'text-accent border-accent/30 bg-accent/10', refund_supplier_confirmed: 'text-success border-success/30 bg-success/10',
  refund_status_updated: 'text-success border-success/30 bg-success/10', refund_agency_notified: 'text-success border-success/30 bg-success/10',
}

function TimelineCard({ t }: { t: TicketDetail }) {
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const q = useQuery({ queryKey: ['timeline', t.id], queryFn: () => api.get<TimelineItem[]>(`/tickets/${t.id}/timeline`) })
  const [mode, setMode] = useState<'INTERNAL_NOTE' | 'EXTERNAL_MESSAGE'>(staff ? 'INTERNAL_NOTE' : 'EXTERNAL_MESSAGE')
  const [text, setText] = useState('')
  const [filter, setFilter] = useState<'all' | 'notes' | 'system'>('all')
  const [nextStatus, setNextStatus] = useState('')
  const macros = useQuery({ queryKey: ['macros', t.id, t.intent], queryFn: () => api.get<MacroSuggestion[]>('/macros', { ticket: t.id }), enabled: staff })
  const mut = useTicketMutation(async () => {
    await api.post(`/tickets/${t.id}/notes`, { content: text, visibility: mode })
    if (nextStatus && t.allowed_transitions.includes(nextStatus as Status)) {
      if (nextStatus === 'RESOLVED') await api.post(`/tickets/${t.id}/resolve`, { resolution_summary: text.slice(0, 500) })
      else await api.patch(`/tickets/${t.id}`, { status: nextStatus })
    }
  }, mode === 'INTERNAL_NOTE' ? 'Internal note added' : 'Reply posted', () => { setText(''); setNextStatus('') })
  const applyMacro = async (id: string) => {
    const m = macros.data?.find((x) => x.id === id)
    if (!m) return
    try {
      const r = await api.post<{ rendered: string; visibility: typeof mode; set_status: string }>(`/macros/${id}/use`, { ticket: t.id })
      setText(r.rendered)
      setMode(r.visibility)
      setNextStatus(r.set_status && t.allowed_transitions.includes(r.set_status as Status) ? r.set_status : '')
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  useEffect(() => {
    const onInsert = (e: Event) => {
      const d = (e as CustomEvent<{ text: string; visibility: typeof mode }>).detail
      setText(d.text)
      setMode(staff ? d.visibility : 'EXTERNAL_MESSAGE')
    }
    window.addEventListener(INSERT_REPLY_EVENT, onInsert)
    return () => window.removeEventListener(INSERT_REPLY_EVENT, onInsert)
  }, [staff])
  const items = (q.data ?? []).filter((i) => filter === 'all' || (filter === 'notes' ? i.kind === 'note' : i.kind === 'event'))
  return (
    <Card>
      <CardHeader title="Activity timeline" icon={<Clock />} action={<Tabs value={filter} onChange={setFilter} items={[{ value: 'all', label: 'All' }, { value: 'notes', label: 'Notes' }, { value: 'system', label: 'Events' }]} />} />
      <div className="border-b border-border p-3">
        {staff && (
          <div className="mb-2 flex flex-wrap items-center gap-1">
            <button onClick={() => setMode('INTERNAL_NOTE')} className={cn('flex items-center gap-1 rounded-md px-2 py-1 text-[12px]', mode === 'INTERNAL_NOTE' ? 'bg-warning/15 text-warning' : 'text-muted hover:text-fg')}><Lock className="size-3" /> Internal note</button>
            <button onClick={() => setMode('EXTERNAL_MESSAGE')} className={cn('flex items-center gap-1 rounded-md px-2 py-1 text-[12px]', mode === 'EXTERNAL_MESSAGE' ? 'bg-accent/15 text-accent' : 'text-muted hover:text-fg')}><MessageSquare className="size-3" /> Reply to agency</button>
            {macros.data && macros.data.length > 0 && (
              <Select aria-label="Insert macro" className="ml-auto h-7 w-[230px] text-[12px]" value="" onChange={(e) => e.target.value && applyMacro(e.target.value)}>
                <option value="">Insert macro…</option>
                {macros.data.some((m) => m.suggested) && <optgroup label={`Suggested for ${intentLabel(t.intent)}`}>{macros.data.filter((m) => m.suggested).map((m) => <option key={m.id} value={m.id}>★ {m.title}</option>)}</optgroup>}
                <optgroup label="All macros">{macros.data.filter((m) => !m.suggested).map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}</optgroup>
              </Select>
            )}
          </div>
        )}
        <Textarea aria-label="Add a note" value={text} onChange={(e) => setText(e.target.value)} rows={text.length > 120 ? 6 : 2} className={cn('min-h-[60px]', mode === 'INTERNAL_NOTE' && 'border-warning/30')}
          placeholder={mode === 'INTERNAL_NOTE' ? 'Internal note: never visible to agencies or suppliers' : 'Message visible to the agency'} />
        <div className="mt-2 flex items-center justify-end gap-3">
          {nextStatus && <label className="flex items-center gap-1.5 text-[11.5px] text-muted"><input type="checkbox" className="accent-[#2D7FE0]" checked onChange={() => setNextStatus('')} /> Also move ticket to <b className="text-fg">{humanize(nextStatus)}</b></label>}
          <Button size="sm" variant={mode === 'INTERNAL_NOTE' ? 'warning' : 'primary'} disabled={!text.trim()} loading={mut.isPending} onClick={() => mut.mutate(undefined)}><Send /> {mode === 'INTERNAL_NOTE' ? 'Add note' : 'Send reply'}</Button>
        </div>
      </div>
      <div className="px-4 py-3">
        {q.isLoading && <SkeletonRows rows={5} className="p-0" />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && items.length === 0 && <EmptyState title="Nothing here yet" />}
        <ol className="relative">
          {items.map((i, idx) => (
            <li key={i.id} className="relative flex gap-3 pb-4">
              {idx < items.length - 1 && <span className="absolute left-[13px] top-7 bottom-0 w-px bg-border" />}
              <span className={cn('z-10 grid size-[27px] shrink-0 place-items-center rounded-full border [&_svg]:size-3.5', EVENT_TONE[i.action] ?? 'border-border bg-surface-2 text-muted')}>{EVENT_ICON[i.action] ?? <GitBranch />}</span>
              <div className="min-w-0 flex-1 pt-0.5">
                <div className="flex flex-wrap items-center gap-x-2 text-[11.5px] text-subtle">
                  <span className="font-medium text-fg/80">{i.actor}</span>
                  <span>{humanize(i.action)}</span>
                  <span>· {fmtDateTime(i.timestamp)}</span>
                  {i.kind === 'note' && i.is_internal && <Badge tone="warning"><Lock className="size-3" /> Internal</Badge>}
                </div>
                {i.kind === 'note' ? (
                  <div className={cn('mt-1 whitespace-pre-wrap rounded-lg border px-3 py-2 text-[12.5px] leading-relaxed', i.is_internal ? 'border-warning/20 bg-warning/[0.04]' : 'border-border bg-surface-2/50')}>{i.summary}</div>
                ) : (
                  <p className="mt-0.5 text-[12.5px] text-fg/90">{i.summary}</p>
                )}
                {Array.isArray(i.metadata?.reasons) && (i.metadata.reasons as string[]).length > 0 && (
                  <ul className="mt-1 flex flex-wrap gap-1">{(i.metadata.reasons as string[]).map((r) => <li key={r} className="rounded bg-bg/50 px-1.5 py-0.5 text-[10.5px] text-muted">{r}</li>)}</ul>
                )}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </Card>
  )
}

function CSATCard({ t }: { t: TicketDetail }) {
  const { user } = useAuth()
  const agency = user?.role === 'AGENCY'
  const [rating, setRating] = useState(0)
  const [hover, setHover] = useState(0)
  const [comment, setComment] = useState('')
  const mut = useTicketMutation(() => api.post(`/tickets/${t.id}/csat`, { rating, comment }), 'Thanks for your feedback')
  const resolved = t.status === 'RESOLVED' || t.status === 'CLOSED'
  if (!resolved) return null
  if (t.csat) {
    return (
      <Card data-testid="csat-result">
        <CardBody className="flex flex-wrap items-center gap-3 text-[12.5px]">
          <Star className="size-4 text-warning" />
          <span className="font-medium">{agency ? 'You rated this resolution' : 'Agency rated this resolution'}</span>
          <Stars value={t.csat.rating} />
          {t.csat.comment && <span className="text-muted">“{t.csat.comment}”</span>}
          <span className="ml-auto text-[11px] text-subtle">{fmtRelative(t.csat.created_at)}</span>
        </CardBody>
      </Card>
    )
  }
  if (!agency) return <Card><CardBody className="flex items-center gap-2 text-[12.5px] text-muted"><Star className="size-4" /> Waiting for the agency's CSAT rating.</CardBody></Card>
  return (
    <Card className="border-warning/25" data-testid="csat-form">
      <CardHeader title="How did we do?" icon={<Star className="text-warning" />} subtitle="Rate how this ticket was resolved. Your feedback goes to the TBO operations lead." />
      <CardBody className="space-y-3">
        <div className="flex items-center gap-1" role="radiogroup" aria-label="Rating" onMouseLeave={() => setHover(0)}>
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} star${n > 1 ? 's' : ''}`} onMouseEnter={() => setHover(n)} onClick={() => setRating(n)}
              className="rounded p-0.5 focus-ring"><Star className={cn('size-6', (hover || rating) >= n ? 'fill-warning text-warning' : 'text-subtle')} /></button>
          ))}
          <span className="ml-2 text-[12px] text-muted">{['', 'Very poor', 'Poor', 'Okay', 'Good', 'Excellent'][hover || rating]}</span>
        </div>
        <Textarea aria-label="Comment" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Anything we could have done better? (optional)" />
        <div className="flex justify-end"><Button variant="primary" size="sm" disabled={!rating} loading={mut.isPending} onClick={() => mut.mutate(undefined)}>Submit rating</Button></div>
      </CardBody>
    </Card>
  )
}

function Stars({ value }: { value: number }) {
  return <span className="inline-flex" aria-label={`${value} out of 5`}>{[1, 2, 3, 4, 5].map((n) => <Star key={n} className={cn('size-4', n <= value ? 'fill-warning text-warning' : 'text-subtle')} />)}</span>
}

function ConversationsCard({ t }: { t: TicketDetail }) {
  const { user } = useAuth()
  const q = useQuery({ queryKey: ['ticket-convs', t.id], queryFn: () => api.get<Paginated<Conversation>>('/conversations', { ticket: t.id }), enabled: user?.role !== 'AGENCY' })
  if (user?.role === 'AGENCY' || !q.data?.results.length) return null
  return (
    <Card>
      <CardHeader title="Conversations" icon={<MessagesSquare />} subtitle="Recipients are owned by each conversation, not by the ticket assignee" />
      <div className="divide-y divide-border/60">
        {q.data.results.map((c) => (
          <Link key={c.id} to={`/conversations/${c.id}`} className="flex items-start gap-3 px-4 py-2.5 hover:bg-surface-2/50">
            <Badge tone={c.conversation_type === 'SUPPLIER' ? 'cyan' : c.conversation_type === 'AGENCY' ? 'accent' : 'neutral'}>{humanize(c.conversation_type)}</Badge>
            <div className="min-w-0 flex-1">
              <div className="truncate text-[12.5px] font-medium">{c.subject}</div>
              <div className="mt-0.5 flex flex-wrap gap-1" data-testid="ticket-conv-recipients">{c.recipients.map((r) => <span key={r.id} className="rounded bg-bg/60 px-1.5 py-0.5 text-[10.5px] text-muted">{r.email}</span>)}</div>
            </div>
            <span className="shrink-0 text-[11px] text-subtle">{humanize(c.status)} · {c.message_count} msg</span>
          </Link>
        ))}
      </div>
    </Card>
  )
}

// ------------------------------------------------------------------ right
function IntelligencePanel({ t }: { t: TicketDetail }) {
  const qc = useQueryClient()
  const intel = useQuery({ queryKey: ['intel', t.id, t.updated_at], queryFn: () => api.get<Intelligence>(`/tickets/${t.id}/intelligence`) })
  const related = useQuery({ queryKey: ['related', t.id], queryFn: () => api.get<RelatedTicket[]>(`/tickets/${t.id}/related`) })
  const [linkOpen, setLinkOpen] = useState(false)
  const reclassify = useMutation({
    mutationFn: () => api.post(`/tickets/${t.id}/reclassify`),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Re-classified') },
    onError: (e) => toast.error(e.message),
  })
  const d = intel.data
  return (
    <div className="space-y-4">
      <SuggestedAnswerCard t={t} />
      <Card>
        <CardHeader title="Related tickets" icon={<Link2 />} subtitle={related.data ? `${related.data.filter((r) => r.relationship_type === 'SAME_TBOH').length} share ${t.tboh}` : undefined} action={<Button size="sm" variant="ghost" onClick={() => setLinkOpen(true)}>Link</Button>} />
        <div className="max-h-[300px] divide-y divide-border/50 overflow-y-auto" data-testid="related-tickets">
          {related.isLoading && <SkeletonRows rows={3} />}
          {related.data?.length === 0 && <EmptyState title="No related tickets" description="No other tickets share this TBOH, agency intent or supplier issue." />}
          {related.data?.map((r) => (
            <Link key={r.id} to={`/tickets/${r.id}`} className="block px-4 py-2.5 hover:bg-surface-2/50">
              <div className="flex items-center gap-2 text-[12px]">
                <span className="mono text-accent">{r.ticket_number}</span>
                <StatusBadge value={r.status} />
                <span className="ml-auto text-[11px] text-subtle">{fmtRelative(r.created_at)}</span>
              </div>
              <div className="mt-0.5 truncate text-[12.5px]">{r.title}</div>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                <Badge tone={r.relationship_type === 'SAME_TBOH' ? 'cyan' : r.relationship_type === 'MANUAL' ? 'violet' : 'neutral'}>{r.reasons[0]?.split(' — ')[0]}</Badge>
                <span className="text-[11px] text-subtle">{intentLabel(r.intent)}</span>
              </div>
            </Link>
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader title="AI summary & next actions" icon={<Sparkles className="text-cyan" />} />
        <CardBody className="space-y-3">
          {!d ? <SkeletonRows rows={3} className="p-0" /> : (
            <>
              <p className="text-[12.5px] leading-relaxed text-fg/90">{d.summary}</p>
              {d.classification && (
                <div className="rounded-lg border border-border bg-bg/40 px-3 py-2 text-[12px]">
                  <div className="flex items-center gap-1.5"><Bot className="size-3.5 text-cyan" /><span className="font-medium">{intentLabel(d.classification.intent)}</span><Badge tone={d.classification.confidence >= 0.6 ? 'success' : 'warning'}>{Math.round(d.classification.confidence * 100)}%</Badge>
                    <button onClick={() => reclassify.mutate()} className="ml-auto text-[11px] text-accent hover:underline" disabled={reclassify.isPending}>{reclassify.isPending ? 'Running…' : 'Re-run'}</button></div>
                  <p className="mt-1 text-muted">{d.classification.reasoning}</p>
                  <p className="mt-1 text-[10.5px] text-subtle">via {d.classification_provider}</p>
                </div>
              )}
              <div>
                <div className="label mb-1.5">Suggested next actions</div>
                <ul className="space-y-1.5">
                  {d.next_actions.length === 0 && <li className="text-[12px] text-muted">No outstanding actions.</li>}
                  {d.next_actions.map((a) => (
                    <li key={a.code} className="flex items-start gap-2 text-[12.5px]"><ChevronRight className="mt-0.5 size-3.5 shrink-0 text-accent" />{a.label}</li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Routing" icon={<Route />} subtitle="Deterministic weighted scoring" />
        <CardBody className="space-y-3 text-[12.5px]">
          {!d ? <SkeletonRows rows={3} className="p-0" /> : (
            <>
              {d.last_assignment && (
                <div className="rounded-lg border border-success/25 bg-success/5 p-3" data-testid="assignment-explanation">
                  <div className="flex items-center gap-2"><Avatar name={d.last_assignment.new_agent?.name} size="sm" /><span className="font-medium">Assigned to {d.last_assignment.new_agent?.name}</span><Badge tone="neutral">{humanize(d.last_assignment.method)}</Badge></div>
                  {d.last_assignment.routing_reason.length > 0 && <ul className="mt-2 space-y-1">{d.last_assignment.routing_reason.map((r) => <li key={r} className="flex gap-1.5 text-muted"><CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />{r}</li>)}</ul>}
                  <div className="mt-1.5 text-[11px] text-subtle">{fmtDateTime(d.last_assignment.assigned_at)}{d.last_assignment.routing_score ? ` · score ${d.last_assignment.routing_score}` : ''}</div>
                </div>
              )}
              {d.routing.recommended && d.routing.recommended.agent_id !== t.assigned_agent?.id && (
                <div className="rounded-lg border border-border bg-bg/40 p-3">
                  <div className="text-muted">Current best match: <b className="text-fg">{d.routing.recommended.name}</b> ({d.routing.recommended.score})</div>
                  <ScoreBreakdown c={d.routing.recommended} />
                </div>
              )}
              {!d.routing.recommended && <p className="text-warning">{d.routing.explanation}</p>}
            </>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="SLA explanation" icon={<Timer />} />
        <CardBody className="space-y-2 text-[12.5px]">
          {!d ? <SkeletonRows rows={2} className="p-0" /> : (
            <>
              <div className="flex flex-wrap gap-1.5"><SLABadge value={d.sla_explanation.status} /><UrgencyBadge value={d.sla_explanation.urgency} /><Badge tone="neutral">risk {d.sla_explanation.risk_score}</Badge></div>
              <ul className="space-y-1">{d.sla_explanation.reasons.map((r) => <li key={r} className="flex gap-1.5 text-muted"><ChevronRight className="mt-0.5 size-3.5 shrink-0" />{r}</li>)}</ul>
              {d.escalation.recommended && t.status !== 'ESCALATED' && (
                <div className="rounded-lg border border-warning/30 bg-warning/5 p-2.5 text-[12px]"><b className="text-warning">Escalation recommended</b>: {d.escalation.reason_label ?? 'travel urgency'} → {d.escalation.manager?.name}</div>
              )}
            </>
          )}
        </CardBody>
      </Card>
      <AgencyHistoryMini agencyId={t.agency} ticketId={t.id} />
      <LinkDialog t={t} open={linkOpen} onOpenChange={setLinkOpen} />
    </div>
  )
}

function AgencyHistoryMini({ agencyId, ticketId }: { agencyId: string; ticketId: string }) {
  const a = useQuery({ queryKey: ['agency', agencyId], queryFn: () => api.get<Agency>(`/agencies/${agencyId}`) })
  const tk = useQuery({ queryKey: ['agency-tickets', agencyId], queryFn: () => api.get<TicketListItem[]>(`/agencies/${agencyId}/tickets`) })
  return (
    <Card>
      <CardHeader title="Agency history" icon={<Users />} action={<Link to={`/agencies/${agencyId}`} className="text-[12px] text-accent hover:underline">Profile</Link>} />
      <CardBody className="space-y-3 text-[12.5px]">
        {a.data && (
          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold">{a.data.total_tickets}</div><div className="text-[10.5px] text-subtle">tickets</div></div>
            <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold">{a.data.open_tickets}</div><div className="text-[10.5px] text-subtle">open</div></div>
            <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold">{a.data.sla_compliance ?? '—'}%</div><div className="text-[10.5px] text-subtle">SLA</div></div>
          </div>
        )}
        <ul className="space-y-1.5">
          {tk.data?.filter((x) => x.id !== ticketId).slice(0, 5).map((x) => (
            <li key={x.id}><Link to={`/tickets/${x.id}`} className="flex items-center gap-2 hover:text-fg"><span className="mono text-accent">{x.ticket_number}</span><span className="truncate text-muted">{x.title}</span></Link></li>
          ))}
        </ul>
      </CardBody>
    </Card>
  )
}

function LinkDialog({ t, open, onOpenChange }: { t: TicketDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [target, setTarget] = useState('')
  const [note, setNote] = useState('')
  const mut = useTicketMutation(() => api.post(`/tickets/${t.id}/link`, { target: target.trim(), note }), 'Tickets linked', () => { onOpenChange(false); setTarget(''); setNote('') })
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Link related ticket" description="Links tickets without merging them; each keeps its own ID and lifecycle."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!target.trim()} loading={mut.isPending} onClick={() => mut.mutate(undefined)}>Link tickets</Button></>}>
      <div className="space-y-3">
        <Field label="Ticket ID" htmlFor="ln-t"><Input id="ln-t" className="mono" placeholder="OPS-10042" value={target} onChange={(e) => setTarget(e.target.value)} /></Field>
        <Field label="Reason" htmlFor="ln-n"><Input id="ln-n" placeholder="e.g. Same guest, different booking" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Dialog>
  )
}
