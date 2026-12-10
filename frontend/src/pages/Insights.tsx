import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Download, Lightbulb, Lock, MessagesSquare, Sparkles, Star, Tags, Target, TrendingUp } from 'lucide-react'
import { toast } from 'sonner'
import { format, parseISO } from 'date-fns'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency, CSATSummary, DistRow, Finding, SeriesRow, Supplier, ThemeRow } from '@/lib/types'
import { INTENTS, PRIORITIES, REGIONS, intentLabel } from '@/lib/constants'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Select } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { EmptyState, ErrorState, PageHeader, Skeleton, Stat } from '@/components/ui/misc'
import { BarList, C, ChartTooltip, PRIORITY_COLOR, axisProps } from '@/components/charts'
import { cn, fmtHours, humanize } from '@/lib/utils'

interface Overview {
  scope: 'full' | 'limited'
  totals: { tickets: number; open: number; avg_resolution_hours: number | null; sla_compliance: number | null; escalated: number }
  most_common_this_week: { intent: string; c: number } | null
  by_intent: DistRow[]
  by_priority: DistRow[]
  by_region: DistRow[]
  by_supplier: { id: string; name: string; count: number; open: number; refund_delay: number }[]
  series: SeriesRow[]
  themes: ThemeRow[]
  region_sla: { region: string; count: number; sla_compliance: number | null; breached_open: number }[]
  findings: Finding[]
}

const dayLabel = (d: string) => format(parseISO(d), 'dd MMM')

export default function InsightsPage() {
  const { user } = useAuth()
  const full = user!.capabilities.view_insights === 'full'
  const [f, setF] = useState({ days: '30', region: '', agency: '', supplier: '', intent: '', priority: '' })
  const q = useQuery({ queryKey: ['insights', f], queryFn: () => api.get<Overview>('/insights/overview', f) })
  const agencies = useQuery({ queryKey: ['agencies'], queryFn: () => api.get<Agency[]>('/agencies') })
  const suppliers = useQuery({ queryKey: ['suppliers'], queryFn: () => api.get<Supplier[]>('/suppliers') })
  const d = q.data
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })
  const dirty = Object.entries(f).some(([k, v]) => (k === 'days' ? v !== '30' : !!v))

  return (
    <div className="space-y-4">
      <PageHeader title="Operations insights" description="Every metric is computed from ticket records; AI narrates findings but never invents numbers."
        actions={<ExportAllButton />} />
      {!full && <div className="flex items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 text-[12.5px] text-muted"><Lock className="size-3.5" /> Limited view: metrics are scoped to tickets assigned to you. Organization-wide findings require a manager role.</div>}
      <Card>
        <div className="flex flex-wrap items-center gap-2 p-3">
          <Select aria-label="Date range" className="w-[140px]" value={f.days} onChange={set('days')}><option value="7">Last 7 days</option><option value="14">Last 14 days</option><option value="30">Last 30 days</option><option value="60">Last 60 days</option></Select>
          <Select aria-label="Region" className="w-[150px]" value={f.region} onChange={set('region')}><option value="">All regions</option>{REGIONS.map((r) => <option key={r}>{r}</option>)}</Select>
          <Select aria-label="Agency" className="w-[170px]" value={f.agency} onChange={set('agency')}><option value="">All agencies</option>{agencies.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>
          <Select aria-label="Supplier" className="w-[190px]" value={f.supplier} onChange={set('supplier')}><option value="">All suppliers</option>{suppliers.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select>
          <Select aria-label="Intent" className="w-[170px]" value={f.intent} onChange={set('intent')}><option value="">All intents</option>{INTENTS.map((i) => <option key={i.value} value={i.value}>{i.label}</option>)}</Select>
          <Select aria-label="Priority" className="w-[130px]" value={f.priority} onChange={set('priority')}><option value="">All priorities</option>{PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}</Select>
          {dirty && <Button size="sm" variant="ghost" onClick={() => setF({ days: '30', region: '', agency: '', supplier: '', intent: '', priority: '' })}>Reset</Button>}
        </div>
      </Card>
      {q.isError && <Card><ErrorState error={q.error} onRetry={() => q.refetch()} /></Card>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {!d ? Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[104px]" />) : (
          <>
            <Stat label="Tickets" value={d.totals.tickets} hint={`${d.totals.open} still open`} />
            <Stat label="SLA compliance" value={d.totals.sla_compliance != null ? `${d.totals.sla_compliance}%` : '—'} tone="success" />
            <Stat label="Avg resolution" value={fmtHours(d.totals.avg_resolution_hours)} tone="accent" />
            <Stat label="Escalated" value={d.totals.escalated} />
            <Stat label="Top issue this week" value={<span className="text-[16px]">{d.most_common_this_week ? intentLabel(d.most_common_this_week.intent) : '—'}</span>} hint={d.most_common_this_week ? `${d.most_common_this_week.c} tickets` : undefined} />
          </>
        )}
      </div>

      {full && (
        <Card>
          <CardHeader title="Findings & recommendations" icon={<Sparkles className="text-cyan" />} subtitle="Issue · supporting evidence · impact · suggested action · relevant tickets" />
          <CardBody>
            {!d ? <Skeleton className="h-40" /> : d.findings.length === 0 ? <EmptyState icon={<Lightbulb />} title="No notable patterns for these filters" /> : (
              <div className="grid gap-3 lg:grid-cols-2" data-testid="findings">
                {d.findings.map((x) => (
                  <div key={x.id} className={cn('rounded-xl border p-4', x.severity === 'high' ? 'border-danger/30 bg-danger/[0.04]' : x.severity === 'medium' ? 'border-warning/25 bg-warning/[0.03]' : 'border-border bg-bg/30')}>
                    <div className="flex items-start gap-2">
                      <Badge tone={x.severity === 'high' ? 'danger' : x.severity === 'medium' ? 'warning' : 'accent'}>{humanize(x.type)}</Badge>
                      <h4 className="text-[13.5px] font-semibold leading-snug">{x.title}</h4>
                    </div>
                    <dl className="mt-2.5 space-y-1.5 text-[12.5px]">
                      <div className="flex gap-2"><dt className="w-16 shrink-0 text-subtle">Evidence</dt><dd className="text-fg/85">{x.evidence}</dd></div>
                      <div className="flex gap-2"><dt className="w-16 shrink-0 text-subtle">Impact</dt><dd className="text-fg/85">{x.impact}</dd></div>
                      <div className="flex gap-2"><dt className="w-16 shrink-0 text-subtle">Action</dt><dd className="flex items-start gap-1 font-medium text-fg"><Target className="mt-0.5 size-3.5 shrink-0 text-accent" />{x.action}</dd></div>
                    </dl>
                    {x.tickets.length > 0 && <div className="mt-2.5 flex flex-wrap gap-1">{x.tickets.map((t) => <Link key={t.id} to={`/tickets/${t.id}`} title={t.title} className="mono rounded bg-bg/60 px-1.5 py-0.5 text-[10.5px] text-accent hover:bg-accent/15">{t.ticket_number}</Link>)}</div>}
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Ticket volume over time" icon={<TrendingUp />} />
          <CardBody>
            {!d ? <Skeleton className="h-56" /> : (
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={d.series}>
                  <CartesianGrid vertical={false} stroke={C.grid} />
                  <XAxis dataKey="date" tickFormatter={dayLabel} {...axisProps} minTickGap={24} />
                  <YAxis {...axisProps} width={24} allowDecimals={false} />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                  <Bar dataKey="created" name="Created" stackId="a" fill={C.accent} />
                  <Bar dataKey="resolved" name="Resolved" fill={C.success} radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="SLA compliance & average resolution time" />
          <CardBody>
            {!d ? <Skeleton className="h-56" /> : (
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={d.series}>
                  <CartesianGrid vertical={false} stroke={C.grid} />
                  <XAxis dataKey="date" tickFormatter={dayLabel} {...axisProps} minTickGap={24} />
                  <YAxis yAxisId="l" {...axisProps} width={30} domain={[0, 100]} unit="%" />
                  <YAxis yAxisId="r" orientation="right" {...axisProps} width={30} unit="h" />
                  <Tooltip content={<ChartTooltip />} />
                  <Line yAxisId="l" dataKey="sla_compliance" name="SLA compliance %" stroke={C.success} strokeWidth={2} dot={false} connectNulls />
                  <Line yAxisId="r" dataKey="avg_resolution_hours" name="Avg resolution (h)" stroke={C.warning} strokeWidth={2} dot={false} connectNulls />
                </LineChart>
              </ResponsiveContainer>
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Tickets by intent" />
          <CardBody>{d ? <BarList rows={d.by_intent.map((r) => ({ key: r.key, label: intentLabel(r.key), value: r.count, sub: r.open ? <span className="text-warning"> · {r.open} open</span> : null }))} onClick={(k) => setF({ ...f, intent: f.intent === k ? '' : k })} /> : <Skeleton className="h-48" />}</CardBody>
        </Card>
        <Card>
          <CardHeader title="Tickets by supplier" subtitle="Refund-delay share highlighted" />
          <CardBody>
            {d ? (d.by_supplier.length ? (
              <ResponsiveContainer width="100%" height={Math.max(160, d.by_supplier.length * 38)}>
                <BarChart data={d.by_supplier} layout="vertical" margin={{ left: 10 }}>
                  <XAxis type="number" hide allowDecimals={false} />
                  <YAxis type="category" dataKey="name" {...axisProps} width={170} />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(255,255,255,0.03)' }} />
                  <Bar dataKey="refund_delay" name="Refund delay" stackId="s" fill={C.danger} barSize={14} />
                  <Bar dataKey="count" name="All tickets" fill={C.accent} fillOpacity={0.45} barSize={14} radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : <EmptyState title="No supplier-linked tickets" />) : <Skeleton className="h-48" />}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Tickets by priority & region" />
          <CardBody className="grid grid-cols-2 gap-4">
            {d ? (
              <>
                <ResponsiveContainer width="100%" height={180}>
                  <PieChart>
                    <Pie data={d.by_priority} dataKey="count" nameKey="label" innerRadius={45} outerRadius={70} paddingAngle={2} stroke="none">
                      {d.by_priority.map((r) => <Cell key={r.key} fill={PRIORITY_COLOR[r.key]} />)}
                    </Pie>
                    <Tooltip content={<ChartTooltip />} />
                  </PieChart>
                </ResponsiveContainer>
                <BarList rows={d.by_region.map((r) => ({ key: r.key, label: r.label, value: r.count }))} color={C.cyan} onClick={(k) => setF({ ...f, region: f.region === k ? '' : k })} />
              </>
            ) : <Skeleton className="col-span-2 h-44" />}
          </CardBody>
        </Card>
        <ThemesCard themes={d?.themes} />
      </div>
      <CSATCard filters={f} />
      {d && d.region_sla.length > 0 && (
        <Card>
          <CardHeader title="SLA performance by region" />
          <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {d.region_sla.map((r) => (
              <div key={r.region} className="rounded-lg border border-border bg-bg/40 p-3">
                <div className="text-[12px] text-muted">{r.region}</div>
                <div className={cn('mt-1 text-[20px] font-semibold tabular-nums', (r.sla_compliance ?? 100) < 75 ? 'text-warning' : 'text-success')}>{r.sla_compliance ?? '—'}%</div>
                <div className="text-[11.5px] text-subtle">{r.count} tickets · {r.breached_open} open breaches</div>
              </div>
            ))}
          </CardBody>
        </Card>
      )}
    </div>
  )
}

function ExportAllButton() {
  const [busy, setBusy] = useState(false)
  return (
    <Button size="sm" loading={busy} title="Every ticket, including archived ones. Streamed, no row limit." onClick={async () => {
      setBusy(true)
      try {
        const r = await api.download('/tickets/export', { as: 'csv', include_archived: 'true' })
        toast.success(`Exported ${r.rows.toLocaleString()} tickets`, { description: `${r.filename} · includes archived · no row cap` })
      } catch (e) { toast.error((e as Error).message) } finally { setBusy(false) }
    }}><Download /> Export all (CSV)</Button>
  )
}

function ThemesCard({ themes }: { themes?: ThemeRow[] }) {
  const [sort, setSort] = useState<'week' | 'period'>('week')
  const [open, setOpen] = useState<string | null>(null)
  const rows = themes ? [...themes].sort((a, b) => sort === 'week' ? b.this_week - a.this_week || b.count - a.count : b.count - a.count) : undefined
  const max = Math.max(1, ...(rows ?? []).map((r) => (sort === 'week' ? r.this_week : r.count)))
  return (
    <Card>
      <CardHeader title="Recurring themes" icon={<Tags />} subtitle="Mined from tickets, supplier/agency conversations and notes"
        action={<div className="flex rounded-lg border border-border p-0.5 text-[11.5px]">{(['week', 'period'] as const).map((k) => <button key={k} type="button" aria-pressed={sort === k} onClick={() => setSort(k)} className={cn('rounded-md px-2 py-0.5', sort === k ? 'bg-surface-3 text-fg' : 'text-muted')}>{k === 'week' ? 'This week' : 'Period'}</button>)}</div>} />
      <div className="divide-y divide-border/50">
        {!rows && <Skeleton className="m-4 h-48" />}
        {rows && rows.length === 0 && <EmptyState title="No themes yet" />}
        {rows?.slice(0, 8).map((t) => {
          const v = sort === 'week' ? t.this_week : t.count
          const conv = t.sources.CONVERSATION ?? 0
          return (
            <div key={t.theme} className="px-4 py-2">
              <button type="button" className="flex w-full items-center gap-2 text-left text-[12.5px]" onClick={() => setOpen(open === t.theme ? null : t.theme)} aria-expanded={open === t.theme}>
                <span className="flex-1 truncate">{t.theme}</span>
                {conv > 0 && <span className="inline-flex items-center gap-0.5 text-[10.5px] text-cyan" title="Found in conversations"><MessagesSquare className="size-3" />{conv}</span>}
                {sort === 'period' && t.open > 0 && <span className="text-[11px] text-warning">{t.open} open</span>}
                {sort === 'week' && <span className="text-[11px] text-subtle">{t.count} in period</span>}
                <span className="w-8 text-right font-semibold tabular-nums">{v}</span>
              </button>
              <div className="mt-1 h-1 overflow-hidden rounded-full bg-surface-3/60"><div className="h-full rounded-full" style={{ width: `${(v / max) * 100}%`, background: C.violet }} /></div>
              {open === t.theme && (
                <ul className="mt-2 space-y-1" aria-label={`Sample tickets for ${t.theme}`}>
                  {t.samples.map((x) => (
                    <li key={x.id}><Link to={`/tickets/${x.id}`} className="flex items-center gap-2 text-[12px] hover:text-fg"><span className="mono text-accent">{x.ticket_number}</span><span className="truncate text-muted">{x.title}</span><span className="ml-auto shrink-0 text-[10.5px] text-subtle">{x.agency}{x.source !== 'TICKET' ? ` · from ${humanize(x.source)}` : ''}</span></Link></li>
                  ))}
                </ul>
              )}
            </div>
          )
        })}
      </div>
    </Card>
  )
}

function CSATCard({ filters }: { filters: Record<string, string> }) {
  const q = useQuery({ queryKey: ['csat', filters], queryFn: () => api.get<CSATSummary>('/insights/csat', filters) })
  const d = q.data
  const maxCount = Math.max(1, ...(d?.distribution ?? []).map((r) => r.count))
  return (
    <Card>
      <CardHeader title="Customer satisfaction (CSAT)" icon={<Star className="text-warning" />} subtitle="Agencies rate each resolved ticket from 1 to 5" />
      {q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !d ? <Skeleton className="m-4 h-32" /> : d.responses === 0 ? <EmptyState title="No ratings in this period" /> : (
        <CardBody className="grid gap-4 lg:grid-cols-[220px_1fr_1fr]">
          <div className="space-y-2">
            <Stat label="Average rating" value={`${d.average?.toFixed(2)} / 5`} tone={(d.average ?? 0) >= 4 ? 'success' : 'warning'} />
            <div className="text-[12px] text-muted">{Math.round((d.satisfied_pct ?? 0) * 100)}% satisfied (4–5★) · {d.responses} ratings · {Math.round((d.response_rate ?? 0) * 100)}% response rate</div>
          </div>
          <div className="space-y-1.5" aria-label="Rating distribution">
            {[...d.distribution].reverse().map((r) => (
              <div key={r.rating} className="flex items-center gap-2 text-[12px]">
                <span className="w-6 tabular-nums text-muted">{r.rating}★</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3/60"><div className="h-full rounded-full" style={{ width: `${(r.count / maxCount) * 100}%`, background: r.rating >= 4 ? C.success : r.rating === 3 ? C.warning : C.danger }} /></div>
                <span className="w-6 text-right tabular-nums">{r.count}</span>
              </div>
            ))}
          </div>
          <div>
            <div className="label mb-1.5">Low scores to follow up</div>
            {d.low_scores.length === 0 ? <p className="text-[12px] text-muted">None in this period.</p> : (
              <ul className="space-y-1.5">
                {d.low_scores.map((x) => (
                  <li key={x.ticket_id} className="text-[12px]"><Link to={`/tickets/${x.ticket_id}`} className="flex items-center gap-2 hover:text-fg"><Badge tone="danger">{x.rating}★</Badge><span className="mono text-accent">{x.ticket_number}</span><span className="truncate text-muted">{x.comment || x.title}</span></Link></li>
                ))}
              </ul>
            )}
          </div>
        </CardBody>
      )}
    </Card>
  )
}
