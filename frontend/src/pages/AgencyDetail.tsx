import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { ArrowLeft, Building2, GitFork, History, Mail, MapPin, Phone, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency, Escalation, TicketListItem } from '@/lib/types'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { EmptyState, ErrorState, Skeleton, SkeletonRows, Stat, Tabs } from '@/components/ui/misc'
import { Badge } from '@/components/ui/badge'
import { TicketTable } from '@/components/TicketTable'
import { BarList, C, ChartTooltip } from '@/components/charts'
import { RelationshipGraph, type GEdge, type GNode } from '@/components/RelationshipGraph'
import { intentLabel } from '@/lib/constants'
import { fmtDateTime, fmtHours, fmtRelative, humanize } from '@/lib/utils'

interface Intel {
  summary: string
  frequent_issues: { intent: string; count: number; open: number }[]
  recurring_suppliers: { id: string; name: string; count: number; open: number }[]
  avg_first_response_minutes: number | null
  repeat_complaints: Record<string, number>
  repeat_complaint_frequency: number
  volume: { date: string; count: number }[]
  graph: { nodes: GNode[]; edges: GEdge[] }
}
interface History {
  activity: { id: string; action: string; summary: string; actor: string; timestamp: string; ticket_number: string | null; ticket_id: string | null }[]
  conversations: { id: string; subject: string; type: string; status: string; created_at: string; ticket_number: string | null; message_count: number }[]
  escalations: Escalation[]
  resolutions: { ticket_number: string; ticket_id: string; title: string; resolution_summary: string; resolved_at: string }[]
}

export default function AgencyDetailPage() {
  const { id = '' } = useParams()
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const [tab, setTab] = useState<'tickets' | 'history' | 'graph'>('graph')
  const a = useQuery({ queryKey: ['agency', id], queryFn: () => api.get<Agency>(`/agencies/${id}`) })
  const intel = useQuery({ queryKey: ['agency-intel', id], queryFn: () => api.get<Intel>(`/agencies/${id}/intelligence`) })
  const tickets = useQuery({ queryKey: ['agency-tickets', id], queryFn: () => api.get<TicketListItem[]>(`/agencies/${id}/tickets`) })
  const hist = useQuery({ queryKey: ['agency-history', id], queryFn: () => api.get<History>(`/agencies/${id}/history`) })
  if (a.isError) return <Card><ErrorState error={a.error} onRetry={() => a.refetch()} /></Card>
  const ag = a.data
  return (
    <div className="space-y-4">
      {staff && <Link to="/agencies" className="flex items-center gap-1 text-[12.5px] text-muted hover:text-fg"><ArrowLeft className="size-3.5" /> Agencies</Link>}
      {!ag ? <Skeleton className="h-24" /> : (
        <div className="card flex flex-wrap items-center gap-5 p-5">
          <div className="grid size-12 place-items-center rounded-xl bg-accent/15 text-accent"><Building2 className="size-6" /></div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2"><h1 className="text-[19px] font-semibold tracking-tight">{ag.name}</h1><Badge tone={ag.tier === 'PLATINUM' ? 'violet' : ag.tier === 'GOLD' ? 'warning' : 'neutral'}>{ag.tier}</Badge><span className="mono text-subtle">{ag.agency_code}</span></div>
            <div className="mt-1.5 flex flex-wrap gap-4 text-[12.5px] text-muted">
              <span className="flex items-center gap-1"><MapPin className="size-3.5" />{ag.country} · {ag.region}</span>
              <span className="flex items-center gap-1"><Mail className="size-3.5" />{ag.email}</span>
              <span className="flex items-center gap-1"><Phone className="size-3.5" />{ag.phone}</span>
            </div>
          </div>
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Total tickets" value={ag?.total_tickets ?? '…'} />
        <Stat label="Open cases" value={ag?.open_tickets ?? '…'} tone={ag?.open_tickets ? 'warning' : undefined} />
        <Stat label="SLA compliance" value={ag?.sla_compliance != null ? `${ag.sla_compliance}%` : '—'} tone="success" />
        <Stat label="Avg resolution" value={fmtHours(ag?.avg_resolution_hours)} />
        <Stat label="Avg first response" value={intel.data?.avg_first_response_minutes != null ? `${intel.data.avg_first_response_minutes}m` : '—'} />
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title="Agency intelligence" icon={<Sparkles className="text-cyan" />} subtitle="Every statement is computed from stored records" />
          <CardBody className="space-y-4">
            {intel.isLoading ? <SkeletonRows rows={3} className="p-0" /> : intel.data && (
              <>
                <p className="text-[13px] leading-relaxed" data-testid="agency-summary">{intel.data.summary}</p>
                <div className="grid gap-5 md:grid-cols-2">
                  <div>
                    <div className="label mb-2">Frequently reported issues</div>
                    <BarList rows={intel.data.frequent_issues.slice(0, 6).map((i) => ({ key: i.intent, label: intentLabel(i.intent), value: i.count, sub: i.open ? <span className="text-warning"> · {i.open} open</span> : null }))} />
                  </div>
                  <div>
                    <div className="label mb-2">Recurring suppliers</div>
                    <BarList color={C.warning} rows={intel.data.recurring_suppliers.slice(0, 6).map((s) => ({ key: s.id, label: s.name, value: s.count, sub: s.open ? <span className="text-warning"> · {s.open} open</span> : null }))} />
                  </div>
                </div>
              </>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Repeat complaints" subtitle="Same intent ≥ 3 times in 30 days" />
          <CardBody className="space-y-3">
            {intel.data && (Object.keys(intel.data.repeat_complaints).length ? (
              <div className="flex flex-wrap gap-1.5">{Object.entries(intel.data.repeat_complaints).map(([k, v]) => <Badge key={k} tone="warning">{intentLabel(k)} ×{v}</Badge>)}</div>
            ) : <p className="text-[12.5px] text-muted">No repeat complaints.</p>)}
            {intel.data && <p className="text-[12px] text-muted">Repeat frequency: <b className="text-fg">{Math.round(intel.data.repeat_complaint_frequency * 100)}%</b> of recent tickets are repeats</p>}
            <div className="label">Ticket volume · 60 days</div>
            <ResponsiveContainer width="100%" height={90}>
              <AreaChart data={intel.data?.volume ?? []}>
                <XAxis dataKey="date" hide />
                <Tooltip content={<ChartTooltip />} />
                <Area dataKey="count" name="Tickets" stroke={C.accent} fill={C.accent} fillOpacity={0.15} strokeWidth={1.5} />
              </AreaChart>
            </ResponsiveContainer>
          </CardBody>
        </Card>
      </div>
      <Tabs value={tab} onChange={setTab} items={[{ value: 'graph', label: <><GitFork className="size-3.5" /> Relationship graph</> }, { value: 'tickets', label: 'Interaction history', count: tickets.data?.length }, { value: 'history', label: <><History className="size-3.5" /> Activity & resolutions</> }]} />
      {tab === 'graph' && (
        <Card>
          <CardHeader title="Agency → TBOH → Tickets → Suppliers → Conversations" subtitle="Hover any node to trace its connections; click tickets or conversations to open them" />
          <CardBody>{intel.isLoading ? <Skeleton className="h-80" /> : intel.data?.graph.nodes.length ? <RelationshipGraph nodes={intel.data.graph.nodes} edges={intel.data.graph.edges} /> : <EmptyState title="No relationships yet" />}</CardBody>
        </Card>
      )}
      {tab === 'tickets' && (
        <Card>{tickets.isLoading ? <SkeletonRows /> : tickets.data?.length ? <TicketTable tickets={tickets.data} columns={['intent', 'status', 'sla', 'agent', 'created']} /> : <EmptyState title="No tickets yet" />}</Card>
      )}
      {tab === 'history' && hist.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader title="Resolution summaries" />
            <div className="divide-y divide-border/50">
              {hist.data.resolutions.length === 0 && <EmptyState title="No resolutions recorded" />}
              {hist.data.resolutions.map((r) => (
                <Link key={r.ticket_id} to={`/tickets/${r.ticket_id}`} className="block px-4 py-2.5 hover:bg-surface-2/50">
                  <div className="flex items-center gap-2 text-[12px]"><span className="mono text-accent">{r.ticket_number}</span><span className="truncate">{r.title}</span><span className="ml-auto shrink-0 text-subtle">{fmtRelative(r.resolved_at)}</span></div>
                  <p className="mt-0.5 text-[12px] text-muted">{r.resolution_summary}</p>
                </Link>
              ))}
            </div>
          </Card>
          <div className="space-y-4">
            {staff && (
              <Card>
                <CardHeader title="Escalations" />
                <div className="divide-y divide-border/50">
                  {hist.data.escalations.length === 0 && <EmptyState title="No escalations" />}
                  {hist.data.escalations.map((e) => (
                    <Link key={e.id} to={`/tickets/${e.ticket}`} className="flex items-center gap-2 px-4 py-2.5 text-[12px] hover:bg-surface-2/50">
                      <span className="mono text-accent">{e.ticket_number}</span><span className="text-muted">{e.reason_label}</span><Badge tone={e.status === 'RESOLVED' ? 'success' : 'violet'} className="ml-auto">{humanize(e.status)}</Badge>
                    </Link>
                  ))}
                </div>
              </Card>
            )}
            <Card>
              <CardHeader title="Conversations" />
              <div className="divide-y divide-border/50">
                {hist.data.conversations.length === 0 && <EmptyState title="No conversations" />}
                {hist.data.conversations.map((c) => (
                  <Link key={c.id} to={staff ? `/conversations/${c.id}` : '#'} className="flex items-center gap-2 px-4 py-2.5 text-[12px] hover:bg-surface-2/50">
                    <Badge tone="cyan">{humanize(c.type)}</Badge><span className="truncate">{c.subject}</span><span className="ml-auto shrink-0 text-subtle">{c.message_count} msg</span>
                  </Link>
                ))}
              </div>
            </Card>
            <Card>
              <CardHeader title="Recent activity" />
              <div className="max-h-80 divide-y divide-border/50 overflow-y-auto">
                {hist.data.activity.slice(0, 25).map((x) => (
                  <div key={x.id} className="px-4 py-2 text-[12px]"><span className="mono mr-1.5 text-accent">{x.ticket_number}</span>{x.summary}<div className="text-[11px] text-subtle">{x.actor} · {fmtDateTime(x.timestamp)}</div></div>
                ))}
              </div>
            </Card>
          </div>
        </div>
      )}
    </div>
  )
}
