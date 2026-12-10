import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Mail, MailWarning, UserRoundCheck } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { HandoffInfo, TicketDetail } from '@/lib/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input } from '@/components/ui/input'
import { fmtDateTime, fmtRelative } from '@/lib/utils'

/** Shows when the AI handed the ticket to a human by email, and lets staff trigger a handoff manually. */
export function HandoffBanner({ t }: { t: TicketDetail }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['handoff', t.id, t.updated_at], queryFn: () => api.get<HandoffInfo>(`/tickets/${t.id}/handoff`) })
  const [view, setView] = useState(false)
  const [ask, setAsk] = useState(false)
  const [reason, setReason] = useState('')
  const mut = useMutation({
    mutationFn: () => api.post(`/tickets/${t.id}/handoff`, { reason }),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Handed off to a human by email'); setAsk(false); setReason('') },
    onError: (e) => toast.error(e.message),
  })
  const d = q.data
  const last = d?.emails[0]
  const needsReview = t.classification_status === 'NEEDS_REVIEW'
  if (!d || (!last && !needsReview)) return null
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-orange/35 bg-orange/[0.06] px-4 py-2.5 text-[12.5px]" data-testid="handoff-banner">
      {last ? <UserRoundCheck className="size-4 shrink-0 text-orange" /> : <MailWarning className="size-4 shrink-0 text-orange" />}
      <div className="min-w-0 flex-1">
        {last ? (
          <>
            <b>AI handed this ticket to a human.</b>{' '}
            Emailed <span className="mono">{last.to.join(', ')}</span> {fmtRelative(last.created_at)}
            {needsReview && <> because it could not classify it confidently</>}.
          </>
        ) : (
          <><b>AI is not confident about this ticket.</b> It is flagged for manual review; no handoff email has gone out.</>
        )}
      </div>
      {last && <Badge tone={last.delivery_status === 'SENT' ? 'success' : last.delivery_status === 'FAILED' ? 'danger' : 'warning'} title={last.backend}>
        {last.delivery_status === 'SIMULATED' ? 'Simulated delivery' : last.delivery_label}
      </Badge>}
      {last && <Button size="sm" variant="ghost" onClick={() => setView(true)}><Mail /> View email</Button>}
      <Button size="sm" variant="warning" onClick={() => setAsk(true)}>{last ? 'Send again' : 'Hand off to a human'}</Button>

      <Dialog open={view} onOpenChange={setView} className="w-[min(680px,96vw)]" title="Handoff email"
        description={last ? `${last.delivery_label} · ${fmtDateTime(last.created_at)} · backend ${last.backend}` : undefined}>
        {last && (
          <div className="space-y-2 text-[12.5px]">
            <div><span className="text-subtle">To:</span> <span className="mono">{last.to.join(', ')}</span></div>
            <div><span className="text-subtle">Subject:</span> {last.subject}</div>
            <pre className="whitespace-pre-wrap rounded-lg border border-border bg-bg/50 p-3 font-sans text-[12.5px] leading-relaxed">{last.body}</pre>
            {!d.smtp_configured && <p className="text-[11.5px] text-muted">No SMTP server is configured, so this email was stored and logged but not actually sent. Set EMAIL_HOST to deliver it for real.</p>}
          </div>
        )}
      </Dialog>
      <Dialog open={ask} onOpenChange={setAsk} title="Hand off to a human" description={`OpsDesk will email ${d.to} with the ticket, the AI's best guess and a link back here.`}
        footer={<><Button variant="ghost" onClick={() => setAsk(false)}>Cancel</Button><Button variant="cta" loading={mut.isPending} onClick={() => mut.mutate()}><Mail /> Send handoff email</Button></>}>
        <Field label="Why does this need a human? (optional)" htmlFor="ho-r"><Input id="ho-r" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Mixed refund and amendment request" /></Field>
      </Dialog>
    </div>
  )
}
