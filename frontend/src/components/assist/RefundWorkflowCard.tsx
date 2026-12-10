import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, CircleDollarSign, ExternalLink, ShieldCheck, Send } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { RefundWorkflow, TicketDetail } from '@/lib/types'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { SkeletonRows } from '@/components/ui/misc'
import { cn, fmtDate, fmtDateTime, humanize } from '@/lib/utils'

const RELEVANT = ['CANCELLATION_REQUEST', 'REFUND_DELAY']
const POLICY_TONE: Record<string, 'success' | 'warning' | 'danger' | 'neutral'> = { FREE: 'success', PENALTY: 'warning', NON_REFUNDABLE: 'danger', UNKNOWN: 'neutral' }
const money = (v: string | null | undefined, cur: string) => (v == null ? '—' : `${cur} ${Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)

/** Guided cancellation & refund workflow. OpsDesk coordinates and records; it never modifies the booking. */
export function RefundWorkflowCard({ t }: { t: TicketDetail }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['refund', t.id], queryFn: () => api.get<RefundWorkflow>(`/tickets/${t.id}/refund-case`) })
  const [f, setF] = useState<Record<string, string>>({})
  const [approved, setApproved] = useState(false)
  const set = (k: string, v: string) => setF((p) => ({ ...p, [k]: v }))
  const stage = q.data?.case?.stage
  useEffect(() => {
    setApproved(false)
    const d = q.data
    if (!d) return
    if (stage === 'SUPPLIER_REQUEST') setF((p) => ({ ...p, content: d.drafts?.supplier_request.body ?? '' }))
    else if (stage === 'NOTIFY_AGENCY') setF((p) => ({ ...p, content: d.drafts?.agency_notice.body ?? '' }))
    else if (stage === 'POLICY_CHECK') setF((p) => ({ ...p, policy_outcome: d.policy_suggestion.outcome, booking_amount: d.case?.booking_amount ?? '' }))
  }, [stage]) // eslint-disable-line react-hooks/exhaustive-deps
  const mut = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<RefundWorkflow>(`/tickets/${t.id}/refund-case`, body),
    onSuccess: (d, body) => {
      qc.setQueryData(['refund', t.id], d)
      qc.invalidateQueries({ predicate: (x) => x.queryKey[0] !== 'refund' })
      toast.success({ start: 'Refund workflow started', check_policy: 'Policy recorded', request_cancellation: 'Cancellation request sent to supplier', confirm_cancellation: 'Supplier confirmation recorded', update_refund: 'Refund status updated', notify_agency: 'Agency notified' }[String(body.action ?? 'start')] ?? 'Saved')
    },
    onError: (e) => toast.error(e.message),
  })
  const resolveMut = useMutation({
    mutationFn: (summary: string) => api.post(`/tickets/${t.id}/resolve`, { resolution_summary: summary }),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Ticket resolved') },
    onError: (e) => toast.error(e.message),
  })
  const d = q.data
  if (!d) return q.isLoading && RELEVANT.includes(t.intent) ? <Card><SkeletonRows rows={3} /></Card> : null
  if (!d.case && !RELEVANT.includes(t.intent)) return null
  const c = d.case
  const cur = c?.currency ?? 'USD'
  const act = (action: string, extra: Record<string, unknown> = {}) => mut.mutate({ action, ...extra })

  return (
    <Card data-testid="refund-workflow">
      <CardHeader title="Cancellation & refund" icon={<CircleDollarSign />} subtitle={c ? `Stage: ${c.stage_label}` : 'Guided workflow with human approval on every external message'}
        action={c && <Badge tone={c.stage === 'COMPLETED' ? 'success' : 'accent'}>{humanize(c.refund_status)}</Badge>} />
      <CardBody className="space-y-4">
        <ol className="grid grid-cols-5 gap-1.5" aria-label="Workflow steps">
          {d.steps.map((s, i) => (
            <li key={s.code} className="flex flex-col items-center gap-1 text-center">
              <span className={cn('flex size-6 items-center justify-center rounded-full border text-[11px] font-semibold',
                s.state === 'done' ? 'border-success bg-success text-white' : s.state === 'current' ? 'border-orange bg-orange text-white' : 'border-border bg-surface-2 text-subtle')}>
                {s.state === 'done' ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className={cn('text-[10.5px] leading-tight', s.state === 'current' ? 'font-semibold text-fg' : 'text-muted')}>{s.label}</span>
            </li>
          ))}
        </ol>

        {c && (
          <div className="grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-4">
            <Stat label="Booking" value={money(c.booking_amount, cur)} />
            <Stat label="Policy" value={c.policy_outcome ? <Badge tone={POLICY_TONE[c.policy_outcome]}>{humanize(c.policy_outcome)}</Badge> : '—'} />
            <Stat label="Expected refund" value={money(c.expected_refund, cur)} />
            <Stat label="Refunded" value={c.refund_amount ? money(c.refund_amount, cur) : c.refund_expected_by ? `due ${fmtDate(c.refund_expected_by)}` : '—'} />
          </div>
        )}

        {(!c || c.stage === 'POLICY_CHECK') && (
          <div className="rounded-lg border border-border bg-bg/40 p-3 text-[12.5px]">
            <div className="flex items-center gap-2"><span className="font-medium">LCD & policy check</span><Badge tone={POLICY_TONE[d.policy_suggestion.outcome]}>{d.policy_suggestion.label}</Badge></div>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-muted">{d.policy_suggestion.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          </div>
        )}

        {!c && d.can_start && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Booking amount" htmlFor="rf-amt" className="w-36"><Input id="rf-amt" type="number" min={0} step="0.01" value={f.booking_amount ?? ''} onChange={(e) => set('booking_amount', e.target.value)} placeholder="e.g. 480" /></Field>
            <Field label="Currency" htmlFor="rf-cur" className="w-24"><Input id="rf-cur" maxLength={3} value={f.currency ?? 'USD'} onChange={(e) => set('currency', e.target.value.toUpperCase())} /></Field>
            <Button variant="cta" loading={mut.isPending} onClick={() => mut.mutate({ action: 'start', booking_amount: f.booking_amount, currency: f.currency ?? 'USD' })}>Start workflow</Button>
          </div>
        )}

        {c?.stage === 'POLICY_CHECK' && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Policy outcome" htmlFor="rf-pol" className="w-56">
              <Select id="rf-pol" value={f.policy_outcome ?? d.policy_suggestion.outcome} onChange={(e) => set('policy_outcome', e.target.value)}>
                {['FREE', 'PENALTY', 'NON_REFUNDABLE', 'UNKNOWN'].map((p) => <option key={p} value={p}>{humanize(p)}{p === d.policy_suggestion.outcome ? ' (suggested)' : ''}</option>)}
              </Select>
            </Field>
            <Field label={`Booking (${cur})`} htmlFor="rf-b" className="w-32"><Input id="rf-b" type="number" min={0} value={f.booking_amount ?? ''} onChange={(e) => set('booking_amount', e.target.value)} /></Field>
            {(f.policy_outcome ?? d.policy_suggestion.outcome) !== 'FREE' && (
              <Field label={`Penalty (${cur})`} htmlFor="rf-p" className="w-32"><Input id="rf-p" type="number" min={0} value={f.penalty_amount ?? ''} onChange={(e) => set('penalty_amount', e.target.value)} /></Field>
            )}
            <Button variant="primary" loading={mut.isPending} onClick={() => act('check_policy', { policy_outcome: f.policy_outcome ?? d.policy_suggestion.outcome, booking_amount: f.booking_amount, penalty_amount: f.penalty_amount, non_refundable: f.policy_outcome === 'NON_REFUNDABLE' })}>Confirm policy</Button>
          </div>
        )}

        {(c?.stage === 'SUPPLIER_REQUEST' || c?.stage === 'NOTIFY_AGENCY') && (
          <div className="space-y-2">
            {c.stage === 'SUPPLIER_REQUEST' && !d.supplier && <p className="text-[12px] text-danger">This ticket has no supplier. Edit the ticket to add one first.</p>}
            {c.policy_notes && c.stage === 'SUPPLIER_REQUEST' && <p className="whitespace-pre-wrap text-[11.5px] text-muted">{c.policy_notes}</p>}
            <Field label={c.stage === 'SUPPLIER_REQUEST' ? `Cancellation request to ${d.supplier ?? 'supplier'} (AI draft, editable)` : 'Refund update to the agency (AI draft, editable)'} htmlFor="rf-msg">
              <Textarea id="rf-msg" rows={8} value={f.content ?? ''} onChange={(e) => set('content', e.target.value)} />
            </Field>
            <label className="flex items-start gap-2 text-[12px]">
              <input type="checkbox" className="mt-0.5 accent-[#2D7FE0]" checked={approved} onChange={(e) => setApproved(e.target.checked)} data-testid="refund-approve" />
              <span>I have reviewed this message and approve sending it {c.stage === 'SUPPLIER_REQUEST' ? `to ${d.supplier ?? 'the supplier'}` : `to ${t.agency_name}`}.</span>
            </label>
            <Button variant="cta" disabled={!approved || (c.stage === 'SUPPLIER_REQUEST' && !d.supplier)} loading={mut.isPending}
              onClick={() => act(c.stage === 'SUPPLIER_REQUEST' ? 'request_cancellation' : 'notify_agency', { approved: true, content: f.content })}>
              <Send /> {c.stage === 'SUPPLIER_REQUEST' ? 'Approve & send to supplier' : 'Approve & notify agency'}
            </Button>
          </div>
        )}

        {c?.stage === 'AWAITING_SUPPLIER' && (
          <div className="space-y-2">
            <p className="text-[12.5px] text-muted">Request sent {fmtDateTime(c.cancellation_requested_at)}. When the supplier confirms, record their reference here.
              {c.supplier_conversation_id && <> <Link to={`/conversations/${c.supplier_conversation_id}`} className="inline-flex items-center gap-1 text-accent hover:underline">Open supplier thread <ExternalLink className="size-3" /></Link></>}</p>
            <div className="flex flex-wrap items-end gap-2">
              <Field label="Supplier cancellation ref" htmlFor="rf-ref" className="w-44"><Input id="rf-ref" className="mono" value={f.supplier_reference ?? ''} onChange={(e) => set('supplier_reference', e.target.value)} placeholder="CXL-…" /></Field>
              <Field label={`Penalty charged (${cur})`} htmlFor="rf-pc" className="w-36"><Input id="rf-pc" type="number" min={0} value={f.penalty_amount ?? ''} onChange={(e) => set('penalty_amount', e.target.value)} placeholder={c.penalty_amount ?? '0'} /></Field>
              <Field label="Refund expected by" htmlFor="rf-exp" className="w-40"><Input id="rf-exp" type="date" value={f.refund_expected_by ?? ''} onChange={(e) => set('refund_expected_by', e.target.value)} /></Field>
              <Button variant="primary" disabled={!f.supplier_reference?.trim()} loading={mut.isPending} onClick={() => act('confirm_cancellation', { supplier_reference: f.supplier_reference, penalty_amount: f.penalty_amount, refund_expected_by: f.refund_expected_by })}>Record confirmation</Button>
            </div>
          </div>
        )}

        {(c?.stage === 'REFUND_TRACKING' || c?.stage === 'NOTIFY_AGENCY') && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Refund status" htmlFor="rf-st" className="w-40">
              <Select id="rf-st" value={f.refund_status ?? (c.stage === 'NOTIFY_AGENCY' ? c.refund_status : 'REFUNDED')} onChange={(e) => set('refund_status', e.target.value)}>
                {['PROCESSING', 'PARTIAL', 'REFUNDED', 'REJECTED'].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </Select>
            </Field>
            <Field label={`Amount refunded (${cur})`} htmlFor="rf-ra" className="w-40"><Input id="rf-ra" type="number" min={0} value={f.refund_amount ?? ''} onChange={(e) => set('refund_amount', e.target.value)} placeholder={c.expected_refund ?? ''} /></Field>
            <Button variant={c.stage === 'NOTIFY_AGENCY' ? 'secondary' : 'primary'} loading={mut.isPending} onClick={() => act('update_refund', { refund_status: f.refund_status ?? (c.stage === 'NOTIFY_AGENCY' ? c.refund_status : 'REFUNDED'), refund_amount: f.refund_amount })}>Update refund</Button>
          </div>
        )}

        {c?.stage === 'COMPLETED' && (
          <div className="space-y-2 rounded-lg border border-success/30 bg-success/5 p-3 text-[12.5px]">
            <div className="font-medium text-success">Workflow complete · agency notified {fmtDateTime(c.agency_notified_at)}</div>
            {d.suggested_resolution && <p className="text-muted">{d.suggested_resolution}</p>}
            {d.suggested_resolution && !['RESOLVED', 'CLOSED'].includes(t.status) && (
              <Button size="sm" variant="primary" loading={resolveMut.isPending} onClick={() => resolveMut.mutate(d.suggested_resolution!)}>Resolve ticket with this summary</Button>
            )}
          </div>
        )}

        <p className="flex items-start gap-1.5 text-[11px] text-subtle"><ShieldCheck className="mt-px size-3.5 shrink-0 text-success" />{d.guardrail}</p>
      </CardBody>
    </Card>
  )
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="rounded-lg border border-border bg-bg/40 px-2.5 py-1.5"><div className="label">{label}</div><div className="mt-0.5 font-medium">{value}</div></div>
}
