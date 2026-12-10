import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, CalendarClock, Hotel, Lock, Send, ShieldCheck } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { PortalThread } from '@/lib/types'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Textarea } from '@/components/ui/input'
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/misc'
import { cn, fmtDateTime, humanize } from '@/lib/utils'

/** Supplier / agency portal: a recipient opens their personal link, reads the thread and replies. No account needed. */
export default function PortalPage() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['portal', token], queryFn: () => api.public<PortalThread>('GET', `/portal/${token}`), retry: false, refetchInterval: 20000 })
  const [text, setText] = useState('')
  const send = useMutation({
    mutationFn: () => api.public<PortalThread>('POST', `/portal/${token}`, { content: text }),
    onSuccess: (d) => { qc.setQueryData(['portal', token], d); setText(''); toast.success('Reply sent to TBO Operations') },
    onError: (e) => toast.error(e.message),
  })
  const d = q.data
  return (
    <div className="min-h-full bg-bg">
      <header className="border-b border-border bg-surface/80">
        <div className="mx-auto flex max-w-3xl items-center gap-2 px-4 py-3">
          <span className="grid size-7 place-items-center rounded-lg bg-accent/15 text-accent"><ShieldCheck className="size-4" /></span>
          <span className="text-[14px] font-semibold">OpsDesk</span>
          <span className="text-[12.5px] text-muted">· {d?.conversation.type === 'AGENCY' ? 'Agency' : 'Supplier'} portal</span>
          {d && <span className="ml-auto text-[12px] text-muted">Signed in by link as <b className="text-fg">{d.recipient.name || d.recipient.email}</b></span>}
        </div>
      </header>
      <main className="mx-auto max-w-3xl space-y-4 px-4 py-6">
        {q.isLoading && <Card><SkeletonRows rows={5} /></Card>}
        {q.isError && <Card><ErrorState error={q.error} /></Card>}
        {d && (
          <>
            <Card>
              <CardHeader title={d.conversation.subject} action={<Badge tone={d.conversation.status === 'AWAITING_RESPONSE' ? 'warning' : d.conversation.status === 'RESPONDED' ? 'success' : 'neutral'}>{d.conversation.status === 'AWAITING_RESPONSE' ? 'Awaiting your reply' : humanize(d.conversation.status)}</Badge>} />
              <CardBody className="grid gap-3 text-[12.5px] sm:grid-cols-3">
                <div><div className="label">Booking (TBOH)</div><div className="mono mt-0.5">{d.conversation.tboh ?? '—'}</div></div>
                <div><div className="label flex items-center gap-1"><CalendarClock className="size-3" /> Check-in</div><div className="mt-0.5">{fmtDateTime(d.conversation.checkin_date)}</div></div>
                <div><div className="label flex items-center gap-1">{d.conversation.type === 'AGENCY' ? <Building2 className="size-3" /> : <Hotel className="size-3" />} Reference</div><div className="mono mt-0.5">{d.conversation.ticket_number ?? '—'}</div></div>
              </CardBody>
            </Card>
            <Card>
              <div className="space-y-3 p-4" aria-label="Messages">
                {d.messages.length === 0 && <EmptyState title="No messages yet" />}
                {d.messages.map((m) => {
                  const inbound = m.direction === 'INBOUND'
                  const mine = inbound && (m.from === d.recipient.name || m.from === d.recipient.email)
                  return (
                    <div key={m.id} className={cn('flex', inbound ? 'justify-end' : 'justify-start')}>
                      <div className={cn('max-w-[85%] rounded-xl border px-3.5 py-2.5 text-[13px] leading-relaxed', inbound ? 'border-accent/30 bg-accent/10' : 'border-border bg-surface-2/60')}>
                        <div className="mb-1 flex items-center gap-2 text-[11px] text-subtle"><span className="font-medium text-fg/80">{mine ? 'You' : m.from}</span><span>{fmtDateTime(m.created_at)}</span></div>
                        <p className="whitespace-pre-wrap">{m.content}</p>
                      </div>
                    </div>
                  )
                })}
              </div>
              <div className="border-t border-border p-4">
                {d.can_reply ? (
                  <>
                    <Textarea aria-label="Your reply" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write your reply to TBO Operations…" maxLength={5000} />
                    <div className="mt-2 flex items-center justify-between gap-3">
                      <span className="flex items-center gap-1 text-[11.5px] text-subtle"><Lock className="size-3" /> This private link is for you only. TBO's internal notes are never shown here.</span>
                      <Button variant="primary" size="sm" disabled={!text.trim()} loading={send.isPending} onClick={() => send.mutate()}><Send /> Send reply</Button>
                    </div>
                  </>
                ) : <p className="text-[12.5px] text-muted">This conversation is closed.</p>}
              </div>
            </Card>
          </>
        )}
      </main>
    </div>
  )
}
