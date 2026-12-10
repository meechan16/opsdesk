import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Bot, ChevronLeft, ChevronRight, Lock, ScrollText, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Paginated } from '@/lib/types'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input, Select } from '@/components/ui/input'
import { EmptyState, ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { fmtDateTime, humanize } from '@/lib/utils'

interface Log { id: string; timestamp: string; actor: string; actor_role: string | null; action: string; entity_type: string; entity_id: string; summary: string; metadata: Record<string, unknown>; is_internal: boolean; ticket_number: string | null; ticket_id: string | null }

export default function AuditPage() {
  const { user } = useAuth()
  const limited = user!.capabilities.view_audit_logs === 'limited'
  const [f, setF] = useState({ search: '', action: '', entity_type: '', ai: '', page: 1 })
  const [open, setOpen] = useState<string | null>(null)
  const actions = useQuery({ queryKey: ['audit-actions'], queryFn: () => api.get<string[]>('/audit-logs/actions') })
  const q = useQuery({ queryKey: ['audit', f], queryFn: () => api.get<Paginated<Log>>('/audit-logs', { ...f, page_size: 30 }), placeholderData: keepPreviousData })
  return (
    <div className="space-y-4">
      <PageHeader title="Audit logs" description="Immutable record of every human and automated action, including AI agent executions and routing decisions." />
      {limited && <div className="flex items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-[12.5px] text-muted"><Lock className="size-3.5" /> Limited view: your own actions and tickets you own.</div>}
      <Card>
        <div className="flex flex-wrap gap-2 border-b border-border p-3">
          <div className="relative w-full max-w-[260px]"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" /><Input aria-label="Search logs" placeholder="Search summary…" className="pl-8" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value, page: 1 })} /></div>
          <Select aria-label="Action" className="w-[200px]" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value, page: 1 })}><option value="">All actions</option>{actions.data?.map((a) => <option key={a} value={a}>{humanize(a)}</option>)}</Select>
          <Select aria-label="Entity" className="w-[150px]" value={f.entity_type} onChange={(e) => setF({ ...f, entity_type: e.target.value, page: 1 })}><option value="">All entities</option>{['ticket', 'conversation', 'user', 'agency', 'setting'].map((a) => <option key={a} value={a}>{humanize(a)}</option>)}</Select>
          <Select aria-label="Actor type" className="w-[150px]" value={f.ai} onChange={(e) => setF({ ...f, ai: e.target.value, page: 1 })}><option value="">All actors</option><option value="true">AI agents only</option></Select>
        </div>
        {q.isLoading ? <SkeletonRows rows={10} /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data?.results.length ? <EmptyState icon={<ScrollText />} title="No log entries" /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-[12.5px]">
              <thead><tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-subtle">{['Timestamp', 'Actor', 'Action', 'Entity', 'Summary'].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {q.data.results.map((l) => (
                  <Fragment key={l.id}>
                    <tr onClick={() => setOpen(open === l.id ? null : l.id)} className="cursor-pointer border-b border-border/50 hover:bg-surface-2/40">
                      <td className="whitespace-nowrap px-4 py-2 mono text-muted">{fmtDateTime(l.timestamp)}</td>
                      <td className="px-4"><span className="flex items-center gap-1.5">{l.actor.startsWith('ai:') ? <Bot className="size-3.5 text-cyan" /> : null}{l.actor}</span>{l.actor_role && <div className="text-[10.5px] text-subtle">{humanize(l.actor_role)}</div>}</td>
                      <td className="px-4"><Badge tone={l.action.startsWith('ai_') ? 'cyan' : l.action.includes('escalat') ? 'violet' : 'neutral'}>{humanize(l.action)}</Badge></td>
                      <td className="px-4">{l.ticket_number ? <Link onClick={(e) => e.stopPropagation()} to={`/tickets/${l.ticket_id}`} className="mono text-accent hover:underline">{l.ticket_number}</Link> : <span className="text-muted">{l.entity_type}</span>}</td>
                      <td className="max-w-[460px] truncate px-4 text-fg/85">{l.summary}</td>
                    </tr>
                    {open === l.id && (
                      <tr className="border-b border-border/50 bg-bg/40"><td colSpan={5} className="px-4 py-3"><pre className="mono max-h-64 overflow-auto whitespace-pre-wrap text-[11px] text-muted">{JSON.stringify({ entity_type: l.entity_type, entity_id: l.entity_id, internal: l.is_internal, ...l.metadata }, null, 2)}</pre></td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {q.data && q.data.count > 0 && (
          <div className="flex items-center justify-between border-t border-border px-4 py-2.5 text-[12px] text-muted">
            <span>{q.data.count} entries · page {f.page}</span>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" disabled={!q.data.previous} onClick={() => setF({ ...f, page: f.page - 1 })} aria-label="Previous page"><ChevronLeft /></Button>
              <Button size="sm" variant="ghost" disabled={!q.data.next} onClick={() => setF({ ...f, page: f.page + 1 })} aria-label="Next page"><ChevronRight /></Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}
