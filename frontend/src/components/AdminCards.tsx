import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Plus, RotateCw, Send, Trash2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { Macro, WebhookDeliveryRow, WebhookEndpoint } from '@/lib/types'
import { INTENTS, intentLabel } from '@/lib/constants'
import { Card, CardHeader } from './ui/card'
import { Button } from './ui/button'
import { Badge } from './ui/badge'
import { Dialog } from './ui/dialog'
import { Field, Input, Select, Textarea } from './ui/input'
import { EmptyState, ErrorState, SkeletonRows } from './ui/misc'
import { fmtDateTime, fmtRelative, humanize } from '@/lib/utils'

// ------------------------------------------------------------------ macros
export function MacrosCard({ canEdit, icon }: { canEdit: boolean; icon: ReactNode }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['macros-all'], queryFn: () => api.get<Macro[]>('/macros') })
  const [open, setOpen] = useState(false)
  const del = useMutation({ mutationFn: (id: string) => api.del(`/macros/${id}`), onSuccess: () => { qc.invalidateQueries(); toast.success('Macro deleted') }, onError: (e) => toast.error(e.message) })
  return (
    <Card>
      <CardHeader title="Macros / canned replies" icon={icon} subtitle="Suggested on tickets by intent. Placeholders: {{agency}} {{tboh}} {{ticket}} {{agent}} {{supplier}} {{checkin}}"
        action={canEdit ? <Button size="sm" onClick={() => setOpen(true)}><Plus /> New</Button> : undefined} />
      <div className="max-h-[360px] divide-y divide-border/50 overflow-y-auto">
        {q.isLoading && <SkeletonRows rows={4} />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data?.length === 0 && <EmptyState title="No macros yet" />}
        {q.data?.map((m) => (
          <div key={m.id} className="group px-4 py-2.5 text-[12.5px]">
            <div className="flex items-center gap-2">
              <span className="font-medium">{m.title}</span>
              <Badge tone={m.visibility === 'INTERNAL_NOTE' ? 'warning' : 'accent'}>{m.visibility === 'INTERNAL_NOTE' ? 'Internal' : 'Reply'}</Badge>
              {m.set_status && <Badge>→ {humanize(m.set_status)}</Badge>}
              <span className="ml-auto text-[11px] text-subtle">used {m.usage_count}×</span>
              {canEdit && <button aria-label={`Delete ${m.title}`} onClick={() => del.mutate(m.id)} className="text-subtle opacity-0 hover:text-danger group-hover:opacity-100"><Trash2 className="size-3.5" /></button>}
            </div>
            <div className="mt-1 flex flex-wrap gap-1">{m.intents.length ? m.intents.map((i) => <span key={i} className="rounded bg-bg/60 px-1.5 py-0.5 text-[10.5px] text-muted">{intentLabel(i)}</span>) : <span className="text-[10.5px] text-subtle">Any intent</span>}</div>
            <p className="mt-1 line-clamp-2 whitespace-pre-wrap text-[11.5px] text-muted">{m.body}</p>
          </div>
        ))}
      </div>
      <NewMacroDialog open={open} onOpenChange={setOpen} />
    </Card>
  )
}

function NewMacroDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient()
  const blank = { title: '', body: '', intents: [] as string[], visibility: 'EXTERNAL_MESSAGE', set_status: '' }
  const [v, setV] = useState(blank)
  const m = useMutation({
    mutationFn: () => api.post('/macros', v),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Macro created'); onOpenChange(false); setV(blank) },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New macro" description="Agents see intent-matched macros first. Inserting a macro fills the composer; the agent still reviews and sends."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!v.title.trim() || !v.body.trim()} loading={m.isPending} onClick={() => m.mutate()}>Create macro</Button></>}>
      <div className="space-y-3">
        <Field label="Title" htmlFor="mc-t"><Input id="mc-t" value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="e.g. Refund: chased with supplier" /></Field>
        <Field label="Body" htmlFor="mc-b"><Textarea id="mc-b" rows={5} value={v.body} onChange={(e) => setV({ ...v, body: e.target.value })} placeholder="Hello {{agency}} team, we have chased {{supplier}} on {{tboh}}…" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type" htmlFor="mc-v"><Select id="mc-v" value={v.visibility} onChange={(e) => setV({ ...v, visibility: e.target.value })}><option value="EXTERNAL_MESSAGE">Reply to agency</option><option value="INTERNAL_NOTE">Internal note</option></Select></Field>
          <Field label="Then move ticket to" htmlFor="mc-s"><Select id="mc-s" value={v.set_status} onChange={(e) => setV({ ...v, set_status: e.target.value })}><option value="">Keep status</option><option value="PENDING">Pending</option><option value="OPEN">Open</option><option value="RESOLVED">Resolved</option></Select></Field>
        </div>
        <Field label="Suggest for intents (none = any)">
          <div className="flex flex-wrap gap-1.5">
            {INTENTS.map((i) => {
              const on = v.intents.includes(i.value)
              return <button key={i.value} type="button" aria-pressed={on} onClick={() => setV({ ...v, intents: on ? v.intents.filter((x) => x !== i.value) : [...v.intents, i.value] })}
                className={on ? 'rounded-full border border-accent/50 bg-accent/10 px-2 py-0.5 text-[11.5px] text-fg' : 'rounded-full border border-border px-2 py-0.5 text-[11.5px] text-muted hover:text-fg'}>{i.label}</button>
            })}
          </div>
        </Field>
      </div>
    </Dialog>
  )
}

// ------------------------------------------------------------------ webhooks
export function WebhooksCard({ icon }: { icon: ReactNode }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['webhooks'], queryFn: () => api.get<{ events: string[]; results: WebhookEndpoint[] }>('/webhooks') })
  const [open, setOpen] = useState(false)
  const [detail, setDetail] = useState<string | null>(null)
  const done = (msg: string) => { qc.invalidateQueries({ queryKey: ['webhooks'] }); qc.invalidateQueries({ queryKey: ['webhook'] }); toast.success(msg) }
  const toggle = useMutation({ mutationFn: (e: WebhookEndpoint) => api.patch(`/webhooks/${e.id}`, { is_active: !e.is_active }), onSuccess: () => done('Webhook updated'), onError: (e) => toast.error(e.message) })
  const test = useMutation({
    mutationFn: (id: string) => api.post<WebhookDeliveryRow>(`/webhooks/${id}/test`),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['webhooks'] }); if (d.success) toast.success(`Ping delivered (HTTP ${d.status_code}, ${d.duration_ms} ms)`); else toast.error(`Ping failed: ${d.error}`) },
    onError: (e) => toast.error(e.message),
  })
  const del = useMutation({ mutationFn: (id: string) => api.del(`/webhooks/${id}`), onSuccess: () => done('Webhook removed'), onError: (e) => toast.error(e.message) })
  return (
    <Card>
      <CardHeader title="Webhooks" icon={icon} subtitle="Signed JSON events on ticket.created and ticket.updated (HMAC-SHA256, idempotency key, delivery log)"
        action={<Button size="sm" onClick={() => setOpen(true)}><Plus /> Add endpoint</Button>} />
      <div className="divide-y divide-border/50">
        {q.isLoading && <SkeletonRows rows={3} />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data?.results.length === 0 && <EmptyState title="No webhook endpoints" description="Add one to push ticket changes to a BI tool, Slack bridge or data warehouse in near real time." />}
        {q.data?.results.map((e) => (
          <div key={e.id} className="px-4 py-2.5 text-[12.5px]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{e.name}</span>
              <Badge tone={e.is_active ? 'success' : 'neutral'}>{e.is_active ? 'Active' : 'Paused'}</Badge>
              {e.events.map((x) => <span key={x} className="mono rounded bg-bg/60 px-1.5 py-0.5 text-[10.5px] text-muted">{x}</span>)}
              <span className="ml-auto text-[11px] text-subtle">{e.deliveries} sent · <span className={e.failures ? 'text-danger' : ''}>{e.failures} failed</span></span>
            </div>
            <div className="mono mt-0.5 truncate text-[11.5px] text-muted">{e.url}</div>
            <div className="mt-1.5 flex flex-wrap gap-1">
              <Button size="sm" variant="ghost" loading={test.isPending && test.variables === e.id} onClick={() => test.mutate(e.id)}><Send /> Send test</Button>
              <Button size="sm" variant="ghost" onClick={() => setDetail(e.id)}>Deliveries</Button>
              <Button size="sm" variant="ghost" onClick={() => toggle.mutate(e)}>{e.is_active ? 'Pause' : 'Resume'}</Button>
              <Button size="sm" variant="ghost" onClick={() => del.mutate(e.id)}><Trash2 /> Remove</Button>
              {e.last_delivery && <span className="ml-auto self-center text-[11px] text-subtle">last: {e.last_delivery.success ? 'ok' : 'failed'} {fmtRelative(e.last_delivery.created_at)}</span>}
            </div>
          </div>
        ))}
      </div>
      <NewWebhookDialog open={open} onOpenChange={setOpen} events={q.data?.events ?? ['ticket.created', 'ticket.updated']} />
      {detail && <WebhookDetailDialog id={detail} onClose={() => setDetail(null)} />}
    </Card>
  )
}

function NewWebhookDialog({ open, onOpenChange, events }: { open: boolean; onOpenChange: (v: boolean) => void; events: string[] }) {
  const qc = useQueryClient()
  const [v, setV] = useState({ name: '', url: '', events: [] as string[] })
  const [created, setCreated] = useState<WebhookEndpoint | null>(null)
  const m = useMutation({
    mutationFn: () => api.post<WebhookEndpoint>('/webhooks', v),
    onSuccess: (ep) => { qc.invalidateQueries({ queryKey: ['webhooks'] }); setCreated(ep); setV({ name: '', url: '', events: [] }) },
    onError: (e) => toast.error(e.message),
  })
  const close = (o: boolean) => { onOpenChange(o); if (!o) setCreated(null) }
  return (
    <Dialog open={open} onOpenChange={close} title={created ? 'Webhook created' : 'Add webhook endpoint'}
      description={created ? 'Copy the signing secret now. Verify each request with HMAC-SHA256 over "<X-OpsDesk-Timestamp>.<raw body>".' : 'Private and loopback addresses are blocked. Each delivery carries X-OpsDesk-Event, X-OpsDesk-Delivery (idempotency key), X-OpsDesk-Timestamp and X-OpsDesk-Signature.'}
      footer={created ? <Button variant="primary" onClick={() => close(false)}>Done</Button> : <><Button variant="ghost" onClick={() => close(false)}>Cancel</Button><Button variant="primary" disabled={!v.name.trim() || !v.url.trim()} loading={m.isPending} onClick={() => m.mutate()}>Add endpoint</Button></>}>
      {created ? (
        <div className="space-y-2 text-[12.5px]">
          <div className="label">Signing secret</div>
          <div className="flex items-center gap-2"><code className="mono flex-1 truncate rounded bg-bg/60 px-2 py-1.5">{created.secret}</code>
            <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(created.secret).then(() => toast.success('Secret copied'))}><Copy /> Copy</Button></div>
        </div>
      ) : (
        <div className="space-y-3">
          <Field label="Name" htmlFor="wh-n"><Input id="wh-n" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="e.g. Ops BI warehouse" /></Field>
          <Field label="URL" htmlFor="wh-u" hint={<button type="button" className="text-accent hover:underline" onClick={() => setV({ ...v, name: v.name || 'Demo echo receiver', url: `${window.location.origin}/api/v1/webhooks/echo` })}>Use the built-in echo receiver for a demo</button>}>
            <Input id="wh-u" type="url" value={v.url} onChange={(e) => setV({ ...v, url: e.target.value })} placeholder="https://hooks.example.com/opsdesk" /></Field>
          <Field label="Events (none = all)">
            <div className="flex gap-3 text-[12.5px]">{events.map((x) => (
              <label key={x} className="flex items-center gap-1.5"><input type="checkbox" className="accent-[#2D7FE0]" checked={v.events.includes(x)} onChange={(e) => setV({ ...v, events: e.target.checked ? [...v.events, x] : v.events.filter((y) => y !== x) })} /><span className="mono">{x}</span></label>
            ))}</div>
          </Field>
        </div>
      )}
    </Dialog>
  )
}

function WebhookDetailDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['webhook', id], queryFn: () => api.get<WebhookEndpoint>(`/webhooks/${id}`) })
  const retry = useMutation({
    mutationFn: (did: string) => api.post<WebhookDeliveryRow>(`/webhooks/deliveries/${did}/retry`),
    onSuccess: (d) => { qc.invalidateQueries({ queryKey: ['webhook', id] }); qc.invalidateQueries({ queryKey: ['webhooks'] }); if (d.success) toast.success('Delivered'); else toast.error(`Still failing: ${d.error}`) },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} className="w-[min(760px,96vw)]" title={q.data ? `Deliveries · ${q.data.name}` : 'Deliveries'} description="Most recent 25 deliveries. Failed ones can be retried; the receiver should de-duplicate on X-OpsDesk-Delivery.">
      {q.isLoading ? <SkeletonRows rows={5} className="p-0" /> : q.data?.recent?.length ? (
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full text-[12px]">
            <thead><tr className="text-left text-[11px] uppercase text-subtle">{['Time', 'Event', 'Ticket', 'Result', 'Attempts', ''].map((h) => <th key={h} className="py-1.5 pr-3 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {q.data.recent.map((d) => (
                <tr key={d.id} className="border-t border-border/40">
                  <td className="mono py-1.5 pr-3 text-muted">{fmtDateTime(d.created_at)}</td>
                  <td className="pr-3"><span className="mono">{d.event}</span>{d.action && <span className="text-subtle"> · {humanize(d.action)}</span>}</td>
                  <td className="mono pr-3 text-accent">{d.ticket_number ?? '—'}</td>
                  <td className="pr-3">{d.success ? <Badge tone="success">HTTP {d.status_code}</Badge> : <Badge tone="danger" title={d.error}>{d.error || 'failed'}</Badge>}</td>
                  <td className="pr-3 tabular-nums">{d.attempts}</td>
                  <td>{!d.success && <Button size="sm" variant="ghost" loading={retry.isPending && retry.variables === d.id} onClick={() => retry.mutate(d.id)}><RotateCw /> Retry</Button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <EmptyState title="No deliveries yet" description="Create or update a ticket, or send a test ping." />}
    </Dialog>
  )
}
