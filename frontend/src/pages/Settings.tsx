import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, Bot, CalendarDays, Clock, Lock, Mail, Route, Save, Timer, Webhook, Wand2 } from 'lucide-react'
import { MacrosCard, WebhooksCard } from '@/components/AdminCards'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { fmtDateTime, humanize } from '@/lib/utils'
import { REGIONS } from '@/lib/constants'

type Settings = { sla_policy: Record<string, { response: number; resolution: number }>; urgency_thresholds: Record<string, number>; routing_weights: Record<string, number>; routing_shifts: { enabled: boolean; ending_soon_minutes: number; after_hours_fallback: boolean }; automation: { auto_assign_on_create: boolean; ai_confidence_threshold: number; handoff_email_enabled: boolean; handoff_email: string }; retention: { archive_after_days: number }; regional_calendar: { enabled: boolean; holidays: Record<string, string[]> } }
interface ArchivalStats { archive_after_days: number; eligible_now: number; archived: number; live: number; policy: string }
interface Resp { settings: Settings; ai: { provider: string; model: string; configured: boolean }; gateway: { supplier_messaging: string; real: boolean }; email?: { backend: string; real: boolean; handoff_default: string } }
interface Exec { id: string; agent_name: string; provider: string; model_name: string; status: string; confidence: number | null; execution_time_ms: number; created_at: string; error: string }

export default function SettingsPage() {
  const { user } = useAuth()
  const lead = user!.capabilities.manage_settings
  const q = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Resp>('/settings') })
  const qc = useQueryClient()
  const ex = useQuery({ queryKey: ['ai-exec'], queryFn: () => api.get<Exec[]>('/ai/executions'), enabled: user!.capabilities.manage_escalations })
  const arch = useQuery({ queryKey: ['archival'], queryFn: () => api.get<ArchivalStats>('/tickets/archival'), enabled: user!.capabilities.manage_escalations })
  const runArchive = useMutation({
    mutationFn: () => api.post<ArchivalStats & { archived: number }>('/tickets/archival'),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Archival run complete') },
    onError: (e) => toast.error(e.message),
  })
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { if (q.data) setS(structuredClone(q.data.settings)) }, [q.data])
  const save = useMutation({
    mutationFn: (key: keyof Settings) => api.put('/settings', { key, value: s![key] }),
    onSuccess: (_, key) => { qc.invalidateQueries(); toast.success(`${humanize(key)} saved`, { description: key.startsWith('sla') || key.startsWith('urgency') || key === 'regional_calendar' ? 'All active SLAs were recalculated.' : undefined }) },
    onError: (e) => toast.error(e.message),
  })
  if (q.isLoading || !s) return <Card><SkeletonRows /></Card>
  if (q.isError) return <Card><ErrorState error={q.error} onRetry={() => q.refetch()} /></Card>
  const num = (v: string) => (v === '' ? 0 : Number(v))
  const SaveBtn = ({ k }: { k: keyof Settings }) => lead ? <Button size="sm" variant="primary" loading={save.isPending && save.variables === k} onClick={() => save.mutate(k)}><Save /> Save</Button> : <Badge><Lock className="size-3" /> Lead only</Badge>
  return (
    <div className="space-y-4">
      <PageHeader title="Settings" description="Business policy is data, not code: SLA targets, travel-urgency thresholds and routing weights are configurable and audited." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="SLA policy (minutes)" icon={<Timer />} subtitle="Proposed demo defaults, not official TBO commitments" action={<SaveBtn k="sla_policy" />} />
          <CardBody>
            <table className="w-full text-[12.5px]">
              <thead><tr className="text-left text-[11px] uppercase text-subtle"><th className="pb-2">Priority</th><th className="pb-2">First response</th><th className="pb-2">Resolution</th></tr></thead>
              <tbody>
                {['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((p) => (
                  <tr key={p}><td className="py-1.5 font-medium">{humanize(p)}</td>
                    {(['response', 'resolution'] as const).map((k) => <td key={k} className="py-1.5 pr-3"><Input aria-label={`${p} ${k}`} type="number" disabled={!lead} value={s.sla_policy[p][k]} onChange={(e) => setS({ ...s, sla_policy: { ...s.sla_policy, [p]: { ...s.sla_policy[p], [k]: num(e.target.value) } } })} /></td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Travel urgency thresholds" icon={<Timer />} action={<SaveBtn k="urgency_thresholds" />} />
          <CardBody className="grid grid-cols-2 gap-3">
            {Object.entries(s.urgency_thresholds).map(([k, v]) => (
              <label key={k} className="space-y-1 text-[12px]"><span className="text-muted">{humanize(k)}</span><Input type="number" step="any" disabled={!lead} value={v} onChange={(e) => setS({ ...s, urgency_thresholds: { ...s.urgency_thresholds, [k]: num(e.target.value) } })} /></label>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Routing weights" icon={<Route />} subtitle="score = region + country + availability + expertise + priority fit + shift − workload penalty" action={<SaveBtn k="routing_weights" />} />
          <CardBody className="grid grid-cols-3 gap-3">
            {Object.entries(s.routing_weights).map(([k, v]) => (
              <label key={k} className="space-y-1 text-[12px]"><span className="text-muted">{humanize(k)}</span><Input type="number" disabled={!lead} value={v} onChange={(e) => setS({ ...s, routing_weights: { ...s.routing_weights, [k]: num(e.target.value) } })} /></label>
            ))}
          </CardBody>
        </Card>
        {s.routing_shifts && (
        <Card>
          <CardHeader title="Time-of-day routing" icon={<Clock />} subtitle="Shift windows are set per agent on the Team page, in the agent's own time zone" action={<SaveBtn k="routing_shifts" />} />
          <CardBody className="space-y-3 text-[12.5px]">
            <label className="flex items-center justify-between"><span className="text-muted">Only auto-assign agents who are on shift</span><input type="checkbox" className="accent-[#2D7FE0]" disabled={!lead} checked={s.routing_shifts.enabled} onChange={(e) => setS({ ...s, routing_shifts: { ...s.routing_shifts, enabled: e.target.checked } })} /></label>
            <label className="flex items-center justify-between gap-3"><span className="text-muted">"Shift ends soon" window (minutes, 30% of shift weight)</span><Input className="w-24" type="number" min={0} max={240} disabled={!lead} value={s.routing_shifts.ending_soon_minutes} onChange={(e) => setS({ ...s, routing_shifts: { ...s.routing_shifts, ending_soon_minutes: num(e.target.value) } })} /></label>
            <label className="flex items-center justify-between"><span className="text-muted">Nobody on shift → after-hours fallback to off-shift agents</span><input type="checkbox" className="accent-[#2D7FE0]" disabled={!lead} checked={s.routing_shifts.after_hours_fallback} onChange={(e) => setS({ ...s, routing_shifts: { ...s.routing_shifts, after_hours_fallback: e.target.checked } })} /></label>
          </CardBody>
        </Card>
        )}
        <Card>
          <CardHeader title="AI & automation" icon={<Bot />} action={<SaveBtn k="automation" />} />
          <CardBody className="space-y-3 text-[12.5px]">
            <div className="flex items-center justify-between"><span className="text-muted">AI provider</span><Badge tone={q.data!.ai.configured ? 'success' : 'neutral'}>{q.data!.ai.provider}</Badge></div>
            <div className="flex items-center justify-between"><span className="text-muted">Model</span><span className="mono">{q.data!.ai.model}</span></div>
            <div className="flex items-center justify-between"><span className="flex items-center gap-1 text-muted"><Mail className="size-3.5" /> Supplier messaging</span><Badge tone="warning">{q.data!.gateway.supplier_messaging}</Badge></div>
            <label className="flex items-center justify-between"><span className="text-muted">Auto-assign on ticket creation</span><input type="checkbox" className="accent-[#2D7FE0]" disabled={!lead} checked={s.automation.auto_assign_on_create} onChange={(e) => setS({ ...s, automation: { ...s.automation, auto_assign_on_create: e.target.checked } })} /></label>
            <label className="flex items-center justify-between gap-3"><span className="text-muted">AI confidence threshold (below → manual review)</span><Input className="w-24" type="number" step="0.05" min={0} max={1} disabled={!lead} value={s.automation.ai_confidence_threshold} onChange={(e) => setS({ ...s, automation: { ...s.automation, ai_confidence_threshold: num(e.target.value) } })} /></label>
            <label className="flex items-center justify-between"><span className="text-muted">Below threshold → email a human (handoff)</span><input type="checkbox" className="accent-[#2D7FE0]" disabled={!lead} checked={s.automation.handoff_email_enabled ?? true} onChange={(e) => setS({ ...s, automation: { ...s.automation, handoff_email_enabled: e.target.checked } })} /></label>
            <label className="flex items-center justify-between gap-3"><span className="text-muted">Handoff email address</span><Input className="w-56" type="email" disabled={!lead} placeholder={q.data!.email?.handoff_default ?? 'ops-triage@tbo.demo'} value={s.automation.handoff_email ?? ''} onChange={(e) => setS({ ...s, automation: { ...s.automation, handoff_email: e.target.value } })} /></label>
            {q.data!.email && <div className="flex items-center justify-between"><span className="flex items-center gap-1 text-muted"><Mail className="size-3.5" /> Email delivery</span><Badge tone={q.data!.email.real ? 'success' : 'warning'}>{q.data!.email.backend}</Badge></div>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Data retention & archival" icon={<Archive />} subtitle="Closed tickets leave live queues after the window; nothing is deleted" action={<SaveBtn k="retention" />} />
          <CardBody className="space-y-3 text-[12.5px]">
            <label className="flex items-center justify-between gap-3"><span className="text-muted">Archive CLOSED tickets after (days)</span><Input className="w-24" type="number" min={1} disabled={!lead} value={s.retention.archive_after_days} onChange={(e) => setS({ ...s, retention: { archive_after_days: num(e.target.value) } })} /></label>
            {arch.data && (
              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold tabular-nums">{arch.data.live}</div><div className="text-[10.5px] text-subtle">live tickets</div></div>
                <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold tabular-nums">{arch.data.archived}</div><div className="text-[10.5px] text-subtle">archived</div></div>
                <div className="rounded-lg bg-bg/40 py-2"><div className="text-[15px] font-semibold tabular-nums">{arch.data.eligible_now}</div><div className="text-[10.5px] text-subtle">eligible now</div></div>
              </div>
            )}
            <p className="text-[11.5px] text-subtle">{arch.data?.policy ?? 'Runs daily via Celery beat.'} Exports and the change feed are uncapped; see docs/DATA_AND_SCALE.md.</p>
            {lead && <Button size="sm" loading={runArchive.isPending} onClick={() => runArchive.mutate()}><Archive /> Run archival now</Button>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Regional calendar" icon={<CalendarDays />} subtitle="A public holiday in the agency's region before check-in raises travel urgency" action={<SaveBtn k="regional_calendar" />} />
          <CardBody className="space-y-2.5 text-[12.5px]">
            <label className="flex items-center justify-between"><span className="text-muted">Use regional holidays in SLA urgency</span><input type="checkbox" className="accent-[#2D7FE0]" disabled={!lead} checked={s.regional_calendar.enabled} onChange={(e) => setS({ ...s, regional_calendar: { ...s.regional_calendar, enabled: e.target.checked } })} /></label>
            {REGIONS.map((r) => (
              <label key={r} className="flex items-center justify-between gap-3"><span className="w-28 text-muted">{r}</span>
                <Input aria-label={`${r} holidays`} placeholder="YYYY-MM-DD, YYYY-MM-DD" disabled={!lead} value={(s.regional_calendar.holidays[r] ?? []).join(', ')}
                  onChange={(e) => setS({ ...s, regional_calendar: { ...s.regional_calendar, holidays: { ...s.regional_calendar.holidays, [r]: e.target.value.split(',').map((x) => x.trim()).filter(Boolean) } } })} /></label>
            ))}
          </CardBody>
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <MacrosCard canEdit={user!.capabilities.manage_escalations} icon={<Wand2 />} />
        {lead ? <WebhooksCard icon={<Webhook />} /> : <Card><CardHeader title="Webhooks" icon={<Webhook />} action={<Badge><Lock className="size-3" /> Lead only</Badge>} /><CardBody className="text-[12.5px] text-muted">Outbound webhooks for ticket create/update are managed by the Operations Lead.</CardBody></Card>}
      </div>
      {ex.data && (
        <Card>
          <CardHeader title="AI agent executions" icon={<Bot />} subtitle="Agent, provider/model, confidence, duration, status, error" />
          <div className="max-h-[360px] overflow-auto">
            <table className="w-full min-w-[760px] text-[12px]">
              <thead><tr className="border-b border-border text-left text-[11px] uppercase text-subtle">{['Time', 'Agent', 'Provider / model', 'Status', 'Confidence', 'Duration'].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {ex.data.map((e) => (
                  <tr key={e.id} className="border-b border-border/40">
                    <td className="mono px-4 py-1.5 text-muted">{fmtDateTime(e.created_at)}</td>
                    <td className="px-4">{e.agent_name}</td>
                    <td className="px-4 text-muted">{e.provider} · {e.model_name}</td>
                    <td className="px-4"><Badge tone={e.status === 'SUCCESS' ? 'success' : e.status === 'FALLBACK' ? 'accent' : 'danger'}>{e.status}</Badge>{e.error && <span className="ml-1 text-danger" title={e.error}>!</span>}</td>
                    <td className="px-4 tabular-nums">{e.confidence != null ? `${Math.round(e.confidence * 100)}%` : '—'}</td>
                    <td className="px-4 tabular-nums text-muted">{e.execution_time_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  )
}
