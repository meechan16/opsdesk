import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownLeft, Bot, ExternalLink, Link2, Lock, MessagesSquare, Plus, Search, Send, ShieldCheck, Sparkles, Trash2, UserPlus, Users } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { Conversation, Message, Paginated } from '@/lib/types'
import { Card, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input, Select, Textarea } from '@/components/ui/input'
import { EmptyState, ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { ConfirmDialog, Dialog } from '@/components/ui/dialog'
import { NewConversationDialog } from '@/components/SupplierConversationDialog'
import { cn, fmtDateTime, fmtRelative, humanize } from '@/lib/utils'

export default function ConversationsPage() {
  const { id } = useParams()
  const nav = useNavigate()
  const [search, setSearch] = useState('')
  const [type, setType] = useState('')
  const [newOpen, setNewOpen] = useState(false)
  const list = useQuery({ queryKey: ['conversations', search, type], queryFn: () => api.get<Paginated<Conversation>>('/conversations', { search, type, page_size: 100 }) })
  return (
    <div className="space-y-4">
      <PageHeader title="Conversations" description="Supplier, agency and internal threads. Recipient lists are owned by the conversation and survive ticket transfers."
        actions={<Button variant="primary" onClick={() => setNewOpen(true)}><Plus /> New conversation</Button>} />
      <div className="grid gap-4 lg:grid-cols-[360px_minmax(0,1fr)]">
        <Card className="flex max-h-[calc(100vh-190px)] flex-col">
          <div className="space-y-2 border-b border-border p-3">
            <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" /><Input aria-label="Search conversations" placeholder="Subject, ticket, recipient…" value={search} onChange={(e) => setSearch(e.target.value)} className="pl-8" /></div>
            <Select aria-label="Type" value={type} onChange={(e) => setType(e.target.value)}><option value="">All types</option><option value="SUPPLIER">Supplier</option><option value="AGENCY">Agency</option><option value="INTERNAL">Internal</option></Select>
          </div>
          <div className="min-h-0 flex-1 divide-y divide-border/50 overflow-y-auto">
            {list.isLoading && <SkeletonRows />}
            {list.isError && <ErrorState error={list.error} onRetry={() => list.refetch()} />}
            {list.data?.results.length === 0 && <EmptyState icon={<MessagesSquare />} title="No conversations" description="Start one from a ticket or with “New conversation”." />}
            {list.data?.results.map((c) => (
              <button key={c.id} onClick={() => nav(`/conversations/${c.id}`)} className={cn('block w-full px-4 py-3 text-left transition-colors hover:bg-surface-2/60', id === c.id && 'bg-accent/8 shadow-[inset_2px_0_0_#4F8CFF]')}>
                <div className="flex items-center gap-2">
                  <Badge tone={c.conversation_type === 'SUPPLIER' ? 'cyan' : c.conversation_type === 'AGENCY' ? 'accent' : 'neutral'}>{humanize(c.conversation_type)}</Badge>
                  {c.ticket_number && <span className="mono text-[11px] text-accent">{c.ticket_number}</span>}
                  <span className="ml-auto text-[11px] text-subtle">{fmtRelative(c.last_message_at ?? c.created_at)}</span>
                </div>
                <div className="mt-1 truncate text-[12.5px] font-medium">{c.subject}</div>
                <div className="mt-0.5 flex items-center gap-2 text-[11px] text-subtle">
                  <span>{c.recipients.length} recipient(s)</span>·<span className={c.status === 'AWAITING_RESPONSE' ? 'text-warning' : c.status === 'RESPONDED' ? 'text-success' : ''}>{humanize(c.status)}</span>
                </div>
              </button>
            ))}
          </div>
        </Card>
        {id ? <ConversationDetail id={id} /> : <Card><EmptyState icon={<MessagesSquare />} title="Select a conversation" description="Choose a thread on the left to view recipients, messages and response tracking." /></Card>}
      </div>
      <NewConversationDialog open={newOpen} onOpenChange={setNewOpen} />
    </div>
  )
}

function ConversationDetail({ id }: { id: string }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['conversation', id], queryFn: () => api.get<Conversation>(`/conversations/${id}`) })
  const [text, setText] = useState('')
  const [mode, setMode] = useState<'EXTERNAL_MESSAGE' | 'INTERNAL_NOTE'>('EXTERNAL_MESSAGE')
  const [confirmSend, setConfirmSend] = useState(false)
  const [aiDrafted, setAiDrafted] = useState(false)
  const [addOpen, setAddOpen] = useState(false)
  const [inboundOpen, setInboundOpen] = useState(false)
  const [removeId, setRemoveId] = useState<string | null>(null)
  const done = (msg: string) => { qc.invalidateQueries(); toast.success(msg) }
  const send = useMutation({
    mutationFn: () => api.post<Message>(`/conversations/${id}/messages`, { content: text, visibility: mode, approved: mode === 'EXTERNAL_MESSAGE', ai_drafted: aiDrafted }),
    onSuccess: (m) => { setText(''); setAiDrafted(false); setConfirmSend(false); done(m.visibility === 'INTERNAL_NOTE' ? 'Internal note added' : m.delivery_status === 'SIMULATED_DELIVERED' ? 'Sent (simulated delivery via mock gateway)' : 'Message sent') },
    onError: (e) => toast.error(e.message),
  })
  const draft = useMutation({
    mutationFn: () => api.post<{ body: string; provider: string }>('/ai/draft-supplier-message', { ticket_id: q.data!.ticket, conversation_id: id }),
    onSuccess: (d) => { setText(d.body); setMode('EXTERNAL_MESSAGE'); setAiDrafted(true); toast.success('AI draft inserted. Review before sending.') },
    onError: (e) => toast.error(e.message),
  })
  const remove = useMutation({ mutationFn: (rid: string) => api.del(`/conversations/${id}/recipients/${rid}`), onSuccess: () => { setRemoveId(null); done('Recipient removed') }, onError: (e) => toast.error(e.message) })

  if (q.isLoading) return <Card><SkeletonRows rows={8} /></Card>
  if (q.isError) return <Card><ErrorState error={q.error} onRetry={() => q.refetch()} /></Card>
  const c = q.data!
  return (
    <Card className="flex max-h-[calc(100vh-190px)] flex-col">
      <CardHeader title={c.subject} subtitle={<span className="flex flex-wrap items-center gap-2">{humanize(c.conversation_type)} conversation{c.ticket_number && <> · <Link to={`/tickets/${c.ticket}`} className="mono text-accent hover:underline">{c.ticket_number}</Link></>}{c.ticket_owner && <> · ticket owner: <b className="text-fg">{c.ticket_owner}</b></>} · created by {c.created_by_name}</span>}
        action={<Badge tone={c.status === 'AWAITING_RESPONSE' ? 'warning' : c.status === 'RESPONDED' ? 'success' : 'neutral'}>{humanize(c.status)}</Badge>} />
      <div className="border-b border-border px-4 py-3">
        <div className="mb-2 flex items-center gap-2"><Users className="size-3.5 text-muted" /><span className="label">Recipients · persist across ticket transfers</span><Button size="sm" variant="ghost" className="ml-auto" onClick={() => setAddOpen(true)}><UserPlus /> Add</Button></div>
        <div className="flex flex-wrap gap-1.5" data-testid="conversation-recipients">
          {c.recipients.length === 0 && <span className="text-[12px] text-muted">No recipients yet.</span>}
          {c.recipients.map((r) => (
            <span key={r.id} className="group inline-flex items-center gap-1.5 rounded-md border border-border bg-surface-2 px-2 py-1 text-[11.5px]">
              <span className="font-medium">{r.name || r.email}</span>{r.name && <span className="text-subtle">{r.email}</span>}
              {r.portal_token && c.conversation_type !== 'INTERNAL' && <PortalLinkButton token={r.portal_token} name={r.name || r.email} />}
              <button aria-label={`Remove ${r.email}`} onClick={() => setRemoveId(r.id)} className="text-subtle opacity-60 hover:text-danger group-hover:opacity-100"><Trash2 className="size-3" /></button>
            </span>
          ))}
        </div>
        {c.response_tracking && (
          <p className={cn('mt-2 text-[11.5px]', c.response_tracking.recommend_follow_up ? 'text-warning' : 'text-muted')}>
            <Bot className="mr-1 inline size-3.5" />{c.response_tracking.summary}{c.response_tracking.recommend_follow_up && ' Follow-up recommended.'}
          </p>
        )}
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
        {c.messages?.length === 0 && <EmptyState title="No messages yet" />}
        {c.messages?.map((m) => (
          <div key={m.id} className={cn('flex', m.direction === 'INBOUND' ? 'justify-start' : 'justify-end')}>
            <div className={cn('max-w-[78%] rounded-xl border px-3.5 py-2.5 text-[12.5px]',
              m.visibility === 'INTERNAL_NOTE' ? 'border-warning/25 bg-warning/[0.05]' : m.direction === 'INBOUND' ? 'border-border bg-surface-2' : 'border-accent/25 bg-accent/[0.07]')}>
              <div className="mb-1 flex flex-wrap items-center gap-1.5 text-[11px] text-subtle">
                {m.direction === 'INBOUND' && <ArrowDownLeft className="size-3" />}
                <span className="font-medium text-fg/80">{m.sender_name}</span><span>· {fmtDateTime(m.created_at)}</span>
                {m.visibility === 'INTERNAL_NOTE' && <Badge tone="warning"><Lock className="size-3" /> Internal note</Badge>}
                {m.ai_drafted && <Badge tone="cyan"><Sparkles className="size-3" /> AI drafted</Badge>}
                {m.delivery_status === 'SIMULATED_DELIVERED' && <Badge tone="neutral" title="Mock supplier gateway: no real email was sent">Simulated delivery</Badge>}
                {m.approved_by_name && m.visibility === 'EXTERNAL_MESSAGE' && m.direction === 'OUTBOUND' && <span className="flex items-center gap-0.5"><ShieldCheck className="size-3 text-success" /> approved by {m.approved_by_name}</span>}
              </div>
              <p className="whitespace-pre-wrap leading-relaxed">{m.content}</p>
              {m.recipients_snapshot.length > 0 && <p className="mt-1.5 text-[10.5px] text-subtle">To: {m.recipients_snapshot.join(', ')}</p>}
            </div>
          </div>
        ))}
      </div>
      <div className="border-t border-border p-3">
        <div className="mb-2 flex flex-wrap items-center gap-1">
          <button onClick={() => setMode('EXTERNAL_MESSAGE')} className={cn('rounded-md px-2 py-1 text-[12px]', mode === 'EXTERNAL_MESSAGE' ? 'bg-accent/15 text-accent' : 'text-muted hover:text-fg')}>External message</button>
          <button onClick={() => setMode('INTERNAL_NOTE')} className={cn('flex items-center gap-1 rounded-md px-2 py-1 text-[12px]', mode === 'INTERNAL_NOTE' ? 'bg-warning/15 text-warning' : 'text-muted hover:text-fg')}><Lock className="size-3" /> Internal note</button>
          <div className="ml-auto flex gap-1">
            {c.conversation_type !== 'INTERNAL' && <Button size="sm" variant="ghost" onClick={() => setInboundOpen(true)}><ArrowDownLeft /> Log reply</Button>}
            {c.ticket && c.conversation_type === 'SUPPLIER' && <Button size="sm" variant="ghost" loading={draft.isPending} onClick={() => draft.mutate()}><Sparkles className="text-cyan" /> {c.response_tracking?.awaiting_response ? 'Draft follow-up' : 'Draft with AI'}</Button>}
          </div>
        </div>
        <Textarea aria-label="Message" rows={3} value={text} onChange={(e) => setText(e.target.value)} className={cn(mode === 'INTERNAL_NOTE' && 'border-warning/30')}
          placeholder={mode === 'INTERNAL_NOTE' ? 'Internal note: never shared with suppliers or agencies' : `Message to ${c.recipients.length} recipient(s)…`} />
        <div className="mt-2 flex items-center justify-between gap-2">
          <span className="text-[11px] text-subtle">{mode === 'EXTERNAL_MESSAGE' ? 'External messages need your explicit approval. Delivery is simulated (mock gateway).' : 'Visible to TBO operations staff only.'}</span>
          <Button size="sm" variant={mode === 'INTERNAL_NOTE' ? 'warning' : 'primary'} disabled={!text.trim()} loading={send.isPending && mode === 'INTERNAL_NOTE'} onClick={() => (mode === 'INTERNAL_NOTE' ? send.mutate() : setConfirmSend(true))}><Send /> {mode === 'INTERNAL_NOTE' ? 'Add note' : 'Review & send'}</Button>
        </div>
      </div>
      <ConfirmDialog open={confirmSend} onOpenChange={setConfirmSend} title="Approve external message" confirmLabel="Approve & send" loading={send.isPending} onConfirm={() => send.mutate()}
        description={`Will be delivered to ${c.recipients.length} recipient(s) via the mock supplier gateway (simulated, no real email).`}>
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1">{c.recipients.map((r) => <Badge key={r.id}>{r.email}</Badge>)}</div>
          <div className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded-lg border border-border bg-bg/50 p-3 text-[12.5px]">{text}</div>
          {aiDrafted && <p className="text-[11.5px] text-cyan">This message was drafted by AI. Your approval is recorded.</p>}
        </div>
      </ConfirmDialog>
      <AddRecipientDialog id={id} open={addOpen} onOpenChange={setAddOpen} />
      <InboundDialog id={id} open={inboundOpen} onOpenChange={setInboundOpen} />
      <ConfirmDialog open={!!removeId} onOpenChange={(v) => !v && setRemoveId(null)} title="Remove recipient?" tone="danger" confirmLabel="Remove" loading={remove.isPending} onConfirm={() => removeId && remove.mutate(removeId)} />
    </Card>
  )
}

function AddRecipientDialog({ id, open, onOpenChange }: { id: string; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient()
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const m = useMutation({ mutationFn: () => api.post(`/conversations/${id}/recipients`, { email, name, recipient_type: 'EXTERNAL_EMAIL' }), onSuccess: () => { qc.invalidateQueries(); toast.success('Recipient added'); onOpenChange(false); setEmail(''); setName('') }, onError: (e) => toast.error(e.message) })
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Add recipient" footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!/^\S+@\S+\.\S+$/.test(email)} loading={m.isPending} onClick={() => m.mutate()}>Add</Button></>}>
      <div className="space-y-3"><Input aria-label="Name" placeholder="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} /><Input aria-label="Email" placeholder="email@supplier.com" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
    </Dialog>
  )
}

function InboundDialog({ id, open, onOpenChange }: { id: string; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient()
  const [content, setContent] = useState('')
  const [sender, setSender] = useState('')
  const m = useMutation({ mutationFn: () => api.post(`/conversations/${id}/inbound`, { content, sender_label: sender }), onSuccess: () => { qc.invalidateQueries(); toast.success('Reply logged'); onOpenChange(false); setContent(''); setSender('') }, onError: (e) => toast.error(e.message) })
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Log inbound reply" description="Record a reply received from the supplier or agency (the mock gateway has no inbox)."
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!content.trim()} loading={m.isPending} onClick={() => m.mutate()}>Log reply</Button></>}>
      <div className="space-y-3"><Input aria-label="From" placeholder="From (e.g. Meera Nair, Alpha refunds)" value={sender} onChange={(e) => setSender(e.target.value)} /><Textarea aria-label="Reply content" value={content} onChange={(e) => setContent(e.target.value)} /></div>
    </Dialog>
  )
}

function PortalLinkButton({ token, name }: { token: string; name: string }) {
  const url = `${window.location.origin}/portal/${token}`
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast.success(`Portal link for ${name} copied`, { description: 'They can read the thread and reply without an account. Removing the recipient revokes the link.' })
    } catch {
      window.prompt('Copy the portal link', url)
    }
  }
  return (
    <span className="inline-flex items-center gap-0.5">
      <button type="button" aria-label={`Copy portal link for ${name}`} title="Copy supplier portal link" onClick={copy} className="text-accent/80 hover:text-accent"><Link2 className="size-3" /></button>
      <a href={url} target="_blank" rel="noreferrer noopener" aria-label={`Open portal as ${name}`} title="Open the portal as this recipient" className="text-accent/80 hover:text-accent"><ExternalLink className="size-3" /></a>
    </span>
  )
}
