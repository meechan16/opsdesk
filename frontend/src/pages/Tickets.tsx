import { useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Archive, ChevronLeft, ChevronRight, Download, FilterX, Globe2, Languages, Link2, Search, Sparkles, Ticket as TicketIcon, X } from 'lucide-react'
import { toast } from 'sonner'
import { useEffect, useState } from 'react'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency, SmartSearchMeta, TeamMember, TicketSearchPage } from '@/lib/types'
import { INTENTS, PRIORITIES, REGIONS, SLA_STATES, STATUSES } from '@/lib/constants'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { EmptyState, ErrorState, PageHeader, SkeletonRows, Tabs } from '@/components/ui/misc'
import { TicketTable } from '@/components/TicketTable'
import { humanize } from '@/lib/utils'

const FILTER_KEYS = ['search', 'mode', 'status', 'priority', 'intent', 'agency', 'region', 'tboh', 'archived', 'assigned', 'sla', 'active', 'needs_review', 'ordering', 'page'] as const

export default function TicketsPage() {
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const [sp, setSp] = useSearchParams()
  const params = Object.fromEntries(FILTER_KEYS.map((k) => [k, sp.get(k) ?? ''])) as Record<(typeof FILTER_KEYS)[number], string>
  const [search, setSearch] = useState(params.search)
  useEffect(() => setSearch(params.search), [params.search])
  useEffect(() => {
    const t = setTimeout(() => { if (search !== params.search) update({ search }) }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search])

  const update = (patch: Partial<Record<(typeof FILTER_KEYS)[number], string>>) => {
    const next = new URLSearchParams(sp)
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    if (!('page' in patch)) next.delete('page')
    setSp(next, { replace: true })
  }

  const page = Number(params.page || 1)
  const smart = params.mode !== 'exact'
  const q = useQuery({
    queryKey: ['tickets', params],
    queryFn: () => api.get<TicketSearchPage>('/tickets', { ...params, mode: smart ? 'smart' : undefined, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  })
  const agencies = useQuery({ queryKey: ['agencies'], queryFn: () => api.get<Agency[]>('/agencies'), enabled: staff })
  const team = useQuery({ queryKey: ['team'], queryFn: () => api.get<TeamMember[]>('/team'), enabled: staff })
  const view = params.archived ? 'archived' : params.region && !params.assigned && !params.sla ? 'region' : params.assigned === 'me' ? 'mine' : params.assigned === 'unassigned' ? 'unassigned' : params.sla === 'AT_RISK,BREACHED' ? 'risk' : params.status === 'ESCALATED' ? 'escalated' : 'all'
  const activeFilters = FILTER_KEYS.filter((k) => !['page', 'ordering', 'mode'].includes(k) && params[k]).length
  const totalPages = q.data ? Math.max(1, Math.ceil(q.data.count / 20)) : 1
  const [exporting, setExporting] = useState(false)
  const runExport = async () => {
    setExporting(true)
    try {
      // Same filters as the list, but every matching row: the export endpoint has no row cap.
      const { page: _p, mode: _m, ...filters } = params
      void _p; void _m
      const r = await api.download('/tickets/export', { ...filters, as: 'csv' })
      toast.success(`Exported ${r.rows.toLocaleString()} tickets`, { description: `${r.filename} · streamed, no row limit` })
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Tickets" description={staff ? 'Organization queue: every ticket keeps its own ID, linked by TBOH, agency and intent.' : 'Requests raised by your agency.'}
        actions={<Button size="sm" onClick={runExport} loading={exporting} title="Download every ticket matching the current filters (no row limit)"><Download /> Export CSV</Button>} />
      {staff && (
        <Tabs value={view} onChange={(v) => {
          const base = { assigned: '', sla: '', status: '', active: '', region: '', archived: '', tboh: '' }
          update({ all: base, mine: { ...base, assigned: 'me', active: 'true' }, unassigned: { ...base, assigned: 'unassigned', active: 'true' }, risk: { ...base, sla: 'AT_RISK,BREACHED', active: 'true' }, escalated: { ...base, status: 'ESCALATED' },
            region: { ...base, region: params.region || REGIONS[0], active: 'true' }, archived: { ...base, archived: 'true' } }[v])
        }} items={[{ value: 'all', label: 'All tickets' }, { value: 'mine', label: 'My queue' }, { value: 'unassigned', label: 'Triage (unassigned)' }, { value: 'region', label: 'By region' }, { value: 'risk', label: 'SLA risk' }, { value: 'escalated', label: 'Escalated' }, { value: 'archived', label: 'Archived' }]} />
      )}
      {staff && view === 'region' && <RegionStrip current={params.region} onPick={(r) => update({ region: r })} />}
      {params.tboh && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-cyan/25 bg-cyan/[0.06] px-4 py-2.5 text-[12.5px]" data-testid="linked-case-view">
          <Link2 className="size-4 text-cyan" />
          <span>Linked-case view for <b className="mono">{params.tboh}</b>: every contact on this booking, including archived ones{q.data ? ` (${q.data.count})` : ''}.</span>
          <Button size="sm" variant="ghost" className="ml-auto" onClick={() => update({ tboh: '' })}><X /> Clear</Button>
        </div>
      )}
      {view === 'archived' && (
        <div className="flex items-center gap-2 rounded-xl border border-border bg-surface-2/40 px-4 py-2.5 text-[12.5px] text-muted">
          <Archive className="size-4" /> Closed tickets past the retention window. They are out of live queues but never deleted, and still searchable, linkable and exportable.
        </div>
      )}
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <div className="flex w-full max-w-[420px] items-center gap-1">
            <div className="relative flex-1">
              {smart ? <Sparkles className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-accent" /> : <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" />}
              <Input aria-label="Search tickets" placeholder={smart ? 'Describe it in any language: "refund nahi mila"…' : 'ID, title, TBOH, agency…'} value={search} onChange={(e) => setSearch(e.target.value)} className="pl-8" />
            </div>
            <div role="group" aria-label="Search mode" className="flex shrink-0 rounded-lg border border-border p-0.5 text-[11.5px]">
              <button type="button" aria-pressed={smart} title="Natural-language, multilingual search" onClick={() => update({ mode: '' })} className={smart ? 'rounded-md bg-accent/15 px-2 py-1 font-medium text-[#8fb4ff]' : 'rounded-md px-2 py-1 text-muted hover:text-fg'}>Smart</button>
              <button type="button" aria-pressed={!smart} title="Exact keyword match on ID, title, TBOH, agency, description" onClick={() => update({ mode: 'exact' })} className={!smart ? 'rounded-md bg-surface-3 px-2 py-1 font-medium text-fg' : 'rounded-md px-2 py-1 text-muted hover:text-fg'}>Exact</button>
            </div>
          </div>
          <Select aria-label="Status filter" className="w-[130px]" value={params.status} onChange={(e) => update({ status: e.target.value, active: '' })}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
          </Select>
          <Select aria-label="Priority filter" className="w-[130px]" value={params.priority} onChange={(e) => update({ priority: e.target.value })}>
            <option value="">All priorities</option>
            {PRIORITIES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
          </Select>
          <Select aria-label="Intent filter" className="w-[170px]" value={params.intent} onChange={(e) => update({ intent: e.target.value })}>
            <option value="">All intents</option>
            {INTENTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </Select>
          {staff && (
            <>
              <Select aria-label="Agency filter" className="w-[170px]" value={params.agency} onChange={(e) => update({ agency: e.target.value })}>
                <option value="">All agencies</option>
                {agencies.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </Select>
              <Select aria-label="Region filter" className="w-[140px]" value={params.region} onChange={(e) => update({ region: e.target.value })}>
                <option value="">All regions</option>
                {REGIONS.map((r) => <option key={r} value={r}>{r}</option>)}
              </Select>
              <Select aria-label="Assignee filter" className="w-[160px]" value={params.assigned} onChange={(e) => update({ assigned: e.target.value })}>
                <option value="">Any assignee</option>
                <option value="me">Assigned to me</option>
                <option value="unassigned">Unassigned</option>
                {team.data?.filter((m) => m.role !== 'LEAD').map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
              </Select>
              <Select aria-label="SLA filter" className="w-[130px]" value={params.sla} onChange={(e) => update({ sla: e.target.value })}>
                <option value="">Any SLA</option>
                {SLA_STATES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
                <option value="AT_RISK,BREACHED">At risk + breached</option>
              </Select>
            </>
          )}
          <Select aria-label="Sort" className="w-[150px]" value={params.ordering || '-created_at'} onChange={(e) => update({ ordering: e.target.value })}>
            <option value="-created_at">Newest first</option>
            <option value="created_at">Oldest first</option>
            <option value="-priority">Priority</option>
            <option value="-risk">SLA risk</option>
            <option value="checkin_date">Check-in soonest</option>
            <option value="-updated_at">Recently updated</option>
          </Select>
          {activeFilters > 0 && <Button variant="ghost" size="sm" onClick={() => setSp(new URLSearchParams(), { replace: true })}><FilterX /> Clear ({activeFilters})</Button>}
        </div>
        {smart && (params.search ? q.data?.search && <SmartSearchBar meta={q.data.search} /> : <SmartSearchExamples onPick={(v) => { setSearch(v); update({ search: v }) }} />)}
        {q.isLoading ? <SkeletonRows rows={10} /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.data && q.data.results.length ? (
          <div className={q.isFetching ? 'opacity-70 transition-opacity' : ''}><TicketTable tickets={q.data.results} columns={staff ? undefined : ['intent', 'status', 'checkin', 'created']} /></div>
        ) : (
          <EmptyState icon={<TicketIcon />} title="No tickets match these filters" description="Try clearing filters or searching by TBOH." action={activeFilters ? <Button size="sm" onClick={() => setSp(new URLSearchParams())}>Clear filters</Button> : undefined} />
        )}
        {q.data && q.data.count > 0 && (
          <div className="flex items-center justify-between border-t border-border px-4 py-2.5 text-[12px] text-muted">
            <span>{q.data.count} tickets · page {page} of {totalPages}</span>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" disabled={!q.data.previous} onClick={() => update({ page: String(page - 1) })} aria-label="Previous page"><ChevronLeft /></Button>
              <Button size="sm" variant="ghost" disabled={!q.data.next} onClick={() => update({ page: String(page + 1) })} aria-label="Next page"><ChevronRight /></Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}

function RegionStrip({ current, onPick }: { current: string; onPick: (r: string) => void }) {
  const counts = useQuery({
    queryKey: ['region-counts'],
    queryFn: async () => Object.fromEntries(await Promise.all(REGIONS.map(async (r) => [r, (await api.get<TicketSearchPage>('/tickets', { region: r, active: 'true', page_size: 1 })).count] as const))),
  })
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4" aria-label="Open tickets by region">
      {REGIONS.map((r) => (
        <button key={r} type="button" onClick={() => onPick(r)} aria-pressed={current === r}
          className={`card flex items-center gap-3 px-4 py-3 text-left transition-colors ${current === r ? 'border-accent/60 bg-accent/5' : 'hover:border-border-strong'}`}>
          <Globe2 className="size-4 text-muted" />
          <span className="flex-1 text-[12.5px] font-medium">{r}</span>
          <span className="text-[18px] font-semibold tabular-nums">{counts.data?.[r] ?? '…'}</span>
          <span className="text-[11px] text-subtle">open</span>
        </button>
      ))}
    </div>
  )
}

const EXAMPLES = ['refund nahi mila', 'paise kat gaye booking nahi hui', 'guest hotel pe phansa hai', 'पैसे वापस नहीं मिले', 'reembolso pendiente', 'naam galat hai voucher pe']

function SmartSearchExamples({ onPick }: { onPick: (v: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 border-b border-border bg-surface-2/30 px-3 py-2 text-[11.5px] text-muted">
      <Sparkles className="size-3.5 text-accent" />
      <span>Smart search understands plain English, Hindi, Hinglish, Spanish, French, German and Arabic. Try:</span>
      {EXAMPLES.map((e) => (
        <button key={e} type="button" onClick={() => onPick(e)} className="rounded-full border border-border px-2 py-0.5 text-fg/80 hover:border-accent/40 hover:text-fg">{e}</button>
      ))}
    </div>
  )
}

function SmartSearchBar({ meta }: { meta: SmartSearchMeta }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 border-b border-border bg-accent/5 px-3 py-2 text-[11.5px] text-muted" aria-label="Search interpretation">
      <Sparkles className="size-3.5 text-accent" />
      {meta.fallback ? (
        <span>Couldn't infer a meaning, so showing exact keyword matches.</span>
      ) : (
        <>
          <span>Understood as</span>
          {meta.intents.slice(0, 2).map((i) => <Badge key={i.value} tone="accent">{i.label}</Badge>)}
          {meta.concepts.filter((c) => !meta.intents.some((i) => i.label === c.label)).slice(0, 4).map((c) => <Badge key={c.key}>{c.label}</Badge>)}
          {meta.keywords.slice(0, 4).map((k) => <Badge key={k} tone="cyan">"{k}"</Badge>)}
          {meta.english && <span className="italic">“{meta.english}”</span>}
        </>
      )}
      <span className="ml-auto inline-flex items-center gap-1"><Languages className="size-3.5" />{meta.languages.join(' + ')} · {meta.engine === 'local-multilingual' ? 'on-device NLP' : 'LLM + NLP'}</span>
    </div>
  )
}
