import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from 'recharts'
import { AlertTriangle, ArrowUpRight, Clock, Flame, Inbox, Lightbulb, ShieldAlert, Sparkles, UserX, Activity as ActivityIcon } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { DistRow, Finding, Paginated, SeriesRow, TicketListItem } from '@/lib/types'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { EmptyState, ErrorState, PageHeader, Skeleton, SkeletonRows, Stat, Avatar } from '@/components/ui/misc'
import { TicketTable } from '@/components/TicketTable'
import { ChartTooltip, C, Legend, axisProps, PRIORITY_COLOR } from '@/components/charts'
import { fmtHours, fmtRelative, humanize, cn } from '@/lib/utils'
import { AvailabilityDot } from '@/components/badges'
import { format, parseISO } from 'date-fns'

interface Overview {
  kpis: { open: number; unassigned: number; at_risk: number; breached: number; escalated: number; avg_resolution_hours: number | null; sla_compliance: number | null; checkin_24h: number }
  series: SeriesRow[]
  by_priority: DistRow[]
}
interface Activity { id: string; action: string; summary: string; actor: string; timestamp: string; ticket_id: string | null; ticket_number: string | null }
interface QueueHealth { agents: { id: string; name: string; role: string; region: string; availability: string; active: number; max_workload: number; high_priority: number; breached: number }[]; teams: { team: string; agents: number; active: number; capacity: number }[]; unassigned: number }

const ACTION_STYLE: Record<string, string> = {
  ticket_created: 'bg-cyan', ticket_assigned: 'bg-accent', ticket_reassigned: 'bg-accent', priority_changed: 'bg-warning',
  conversation_created: 'bg-[#9b7cff]', escalation_triggered: 'bg-danger', ticket_resolved: 'bg-success', escalation_resolved: 'bg-success', status_changed: 'bg-subtle', message_sent: 'bg-[#9b7cff]',
}

const dayLabel = (d: string) => format(parseISO(d), 'dd MMM')

export default function DashboardPage() {
  const { user } = useAuth()
  if (user?.role === 'AGENCY') return <AgencyHome />
  return <OpsDashboard />
}

function OpsDashboard() {
  const { user } = useAuth()
  const ov = useQuery({ queryKey: ['dash-overview'], queryFn: () => api.get<Overview>('/dashboard/overview'), refetchInterval: 30000 })
  const crit = useQuery({ queryKey: ['dash-critical'], queryFn: () => api.get<TicketListItem[]>('/dashboard/critical-tickets'), refetchInterval: 30000 })
  const act = useQuery({ queryKey: ['dash-activity'], queryFn: () => api.get<Activity[]>('/dashboard/activity'), refetchInterval: 20000 })
  const queue = useQuery({ queryKey: ['dash-queue'], queryFn: () => api.get<QueueHealth>('/dashboard/queue-health') })
  const ins = useQuery({ queryKey: ['dash-insights'], queryFn: () => api.get<Finding[]>('/dashboard/insights') })
  const k = ov.data?.kpis
  const hello = new Date().getHours() < 12 ? 'Good morning' : new Date().getHours() < 18 ? 'Good afternoon' : 'Good evening'

  return (
    <div className="space-y-5">
      <PageHeader title={`${hello}, ${user!.name.split(' ')[0]}`} description="Live operational picture across agencies, suppliers and travel dates." />
      {ov.isError ? <Card><ErrorState error={ov.error} onRetry={() => ov.refetch()} /></Card> : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {!k ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[104px] rounded-xl" />) : (
            <>
              <Link to="/tickets?active=true"><Stat label="Open tickets" value={k.open} icon={<Inbox />} hint={`${k.checkin_24h} with check-in < 24h`} /></Link>
              <Link to="/tickets?assigned=unassigned&active=true"><Stat label="Unassigned" value={k.unassigned} icon={<UserX />} tone={k.unassigned ? 'warning' : undefined} hint="Awaiting routing" /></Link>
              <Link to="/tickets?sla=AT_RISK"><Stat label="SLA at risk" value={k.at_risk} icon={<AlertTriangle />} tone="warning" hint="Travel-aware" /></Link>
              <Link to="/tickets?sla=BREACHED&active=true"><Stat label="SLA breached" value={k.breached} icon={<Flame />} tone="danger" hint="Open & past target" /></Link>
              <Link to="/escalations"><Stat label="Escalated" value={k.escalated} icon={<ShieldAlert />} hint="With escalation managers" /></Link>
              <Stat label="Avg resolution" value={fmtHours(k.avg_resolution_hours)} icon={<Clock />} hint={`SLA compliance ${k.sla_compliance ?? '—'}% · 30d`} tone="accent" />
            </>
          )}
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title="Operational overview" subtitle="Last 14 days · computed from ticket records" action={<Legend items={[{ label: 'Created', color: C.accent }, { label: 'Resolved', color: C.success }, { label: 'Open backlog', color: C.cyan }]} />} />
          <CardBody className="grid gap-4 md:grid-cols-2">
            {!ov.data ? <Skeleton className="col-span-2 h-56" /> : (
              <>
                <div>
                  <div className="label mb-2">Created vs resolved</div>
                  <ResponsiveContainer width="100%" height={180}>
                    <BarChart data={ov.data.series} barGap={2}>
                      <CartesianGrid vertical={false} stroke={C.grid} />
                      <XAxis dataKey="date" tickFormatter={dayLabel} {...axisProps} interval={3} />
                      <YAxis {...axisProps} width={24} allowDecimals={false} />
                      <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                      <Bar dataKey="created" name="Created" fill={C.accent} radius={[3, 3, 0, 0]} />
                      <Bar dataKey="resolved" name="Resolved" fill={C.success} radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div>
                  <div className="label mb-2">Open ticket trend</div>
                  <ResponsiveContainer width="100%" height={180}>
                    <AreaChart data={ov.data.series}>
                      <defs><linearGradient id="openFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C.cyan} stopOpacity={0.35} /><stop offset="1" stopColor={C.cyan} stopOpacity={0} /></linearGradient></defs>
                      <CartesianGrid vertical={false} stroke={C.grid} />
                      <XAxis dataKey="date" tickFormatter={dayLabel} {...axisProps} interval={3} />
                      <YAxis {...axisProps} width={24} allowDecimals={false} />
                      <Tooltip content={<ChartTooltip />} />
                      <Area dataKey="open" name="Open backlog" stroke={C.cyan} fill="url(#openFill)" strokeWidth={2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
                <div>
                  <div className="label mb-2">SLA compliance (resolved per day)</div>
                  <ResponsiveContainer width="100%" height={150}>
                    <LineChart data={ov.data.series}>
                      <CartesianGrid vertical={false} stroke={C.grid} />
                      <XAxis dataKey="date" tickFormatter={dayLabel} {...axisProps} interval={3} />
                      <YAxis {...axisProps} width={30} domain={[0, 100]} unit="%" />
                      <Tooltip content={<ChartTooltip unit="%" />} />
                      <Line dataKey="sla_compliance" name="Compliance" stroke={C.success} strokeWidth={2} dot={{ r: 2 }} connectNulls />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <div>
                  <div className="label mb-2">Open tickets by priority</div>
                  <ResponsiveContainer width="100%" height={150}>
                    <BarChart data={['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((p) => ({ p: humanize(p), key: p, count: ov.data!.by_priority.find((d) => d.key === p)?.count ?? 0 }))} layout="vertical" margin={{ left: 8 }}>
                      <XAxis type="number" hide allowDecimals={false} />
                      <YAxis type="category" dataKey="p" {...axisProps} width={56} />
                      <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                      <Bar dataKey="count" name="Open" radius={[0, 4, 4, 0]} barSize={14}>
                        {['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((p) => <Cell key={p} fill={PRIORITY_COLOR[p]} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </>
            )}
          </CardBody>
        </Card>

        <Card className="flex flex-col">
          <CardHeader title="AI operational insights" icon={<Sparkles className="text-cyan" />} subtitle="Derived from live metrics · last 7 days" action={<Link to="/insights" className="text-[12px] text-accent hover:underline">All insights</Link>} />
          <div className="flex-1 space-y-2.5 p-3">
            {ins.isLoading && <SkeletonRows rows={4} className="p-0" />}
            {ins.isError && <ErrorState error={ins.error} onRetry={() => ins.refetch()} />}
            {ins.data?.length === 0 && <EmptyState icon={<Lightbulb />} title="No notable patterns this week" />}
            {ins.data?.map((f) => (
              <div key={f.id} className="rounded-lg border border-border bg-surface-2/40 p-3">
                <div className="flex items-start gap-2">
                  <span className={cn('mt-1 size-2 shrink-0 rounded-full', f.severity === 'high' ? 'bg-danger' : f.severity === 'medium' ? 'bg-warning' : 'bg-accent')} />
                  <div className="min-w-0">
                    <p className="text-[12.5px] font-medium leading-snug">{f.title}</p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-muted">{f.evidence}</p>
                    {f.tickets.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {f.tickets.slice(0, 4).map((t) => <Link key={t.id} to={`/tickets/${t.id}`} className="mono rounded bg-bg/60 px-1.5 py-0.5 text-[10.5px] text-accent hover:bg-accent/15">{t.ticket_number}</Link>)}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Critical tickets" icon={<Flame className="text-danger" />} subtitle="Ranked by travel-aware risk score" action={<Link to="/tickets?ordering=-risk&active=true" className="flex items-center gap-1 text-[12px] text-accent hover:underline">Open queue <ArrowUpRight className="size-3.5" /></Link>} />
        {crit.isLoading ? <SkeletonRows /> : crit.isError ? <ErrorState error={crit.error} onRetry={() => crit.refetch()} /> :
          crit.data?.length ? <TicketTable tickets={crit.data} compact columns={['agency', 'intent', 'checkin', 'sla', 'agent', 'status']} /> : <EmptyState title="No critical tickets" description="Nothing urgent right now." />}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Queue health" subtitle={queue.data ? `${queue.data.unassigned} unassigned · workload vs capacity` : ' '} />
          <CardBody className="space-y-4">
            {queue.isLoading && <SkeletonRows rows={5} className="p-0" />}
            {queue.data && (
              <>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {queue.data.teams.map((t) => (
                    <div key={t.team} className="rounded-lg border border-border bg-bg/40 px-3 py-2">
                      <div className="truncate text-[11px] text-subtle">{t.team}</div>
                      <div className="text-[15px] font-semibold tabular-nums">{t.active}<span className="text-[11px] font-normal text-subtle"> / {t.capacity}</span></div>
                    </div>
                  ))}
                </div>
                <div className="space-y-2">
                  {queue.data.agents.filter((a) => a.role !== 'LEAD').map((a) => {
                    const pct = a.max_workload ? Math.min(100, (a.active / a.max_workload) * 100) : 0
                    return (
                      <div key={a.id} className="flex items-center gap-3 text-[12px]">
                        <Avatar name={a.name} size="sm" />
                        <span className="w-32 truncate">{a.name}</span>
                        <AvailabilityDot value={a.availability} />
                        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-3/60">
                          <div className="h-full rounded-full" style={{ width: `${pct}%`, background: pct > 85 ? C.danger : pct > 60 ? C.warning : C.accent }} />
                        </div>
                        <span className="w-12 text-right tabular-nums text-muted">{a.active}/{a.max_workload}</span>
                        {a.breached > 0 ? <span className="w-16 text-right text-danger">{a.breached} breached</span> : <span className="w-16" />}
                      </div>
                    )
                  })}
                </div>
              </>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent activity" icon={<ActivityIcon />} action={<Link to="/audit" className="text-[12px] text-accent hover:underline">Audit log</Link>} />
          <div className="max-h-[420px] overflow-y-auto px-4 py-2">
            {act.isLoading && <SkeletonRows rows={6} className="p-0" />}
            {act.data?.map((a) => (
              <div key={a.id} className="relative flex gap-3 border-l border-border py-2 pl-4">
                <span className={cn('absolute -left-[4.5px] top-3.5 size-2 rounded-full ring-4 ring-surface', ACTION_STYLE[a.action] ?? 'bg-subtle')} />
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] leading-snug text-fg/90">
                    {a.ticket_number && <Link to={`/tickets/${a.ticket_id}`} className="mono mr-1.5 text-accent hover:underline">{a.ticket_number}</Link>}
                    {a.summary}
                  </p>
                  <p className="mt-0.5 text-[11px] text-subtle">{a.actor} · {fmtRelative(a.timestamp)}</p>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  )
}

function AgencyHome() {
  const { user } = useAuth()
  const q = useQuery({ queryKey: ['agency-home'], queryFn: () => api.get<Paginated<TicketListItem>>('/tickets', { page_size: 50 }) })
  const t = q.data?.results ?? []
  const open = t.filter((x) => !['RESOLVED', 'CLOSED'].includes(x.status))
  return (
    <div className="space-y-5">
      <PageHeader title={`Welcome, ${user!.agency_name}`} description="Track your support requests with TBO operations." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Open requests" value={q.data ? open.length : '…'} icon={<Inbox />} />
        <Stat label="Escalated" value={q.data ? t.filter((x) => x.status === 'ESCALATED').length : '…'} icon={<ShieldAlert />} />
        <Stat label="Resolved" value={q.data ? t.filter((x) => x.status === 'RESOLVED' || x.status === 'CLOSED').length : '…'} tone="success" />
        <Stat label="Total" value={q.data?.count ?? '…'} />
      </div>
      <Card>
        <CardHeader title="Your open requests" />
        {q.isLoading ? <SkeletonRows /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : open.length ? <TicketTable tickets={open} columns={['intent', 'status', 'checkin', 'created']} /> : <EmptyState title="No open requests" description="Use “New ticket” to raise an issue with TBO operations." />}
      </Card>
    </div>
  )
}
