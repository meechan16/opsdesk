import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Lock, Mail, Route, Save, Timer } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { fmtDateTime, humanize } from '@/lib/utils'

type Settings = { sla_policy: Record<string, { response: number; resolution: number }>; urgency_thresholds: Record<string, number>; routing_weights: Record<string, number>; automation: { auto_assign_on_create: boolean; ai_confidence_threshold: number } }
interface Resp { settings: Settings; ai: { provider: string; model: string; configured: boolean }; gateway: { supplier_messaging: string; real: boolean } }
interface Exec { id: string; agent_name: string; provider: string; model_name: string; status: string; confidence: number | null; execution_time_ms: number; created_at: string; error: string }

export default function SettingsPage() {
  const { user } = useAuth()
  const lead = user!.capabilities.manage_settings
  const q = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Resp>('/settings') })
  const ex = useQuery({ queryKey: ['ai-exec'], queryFn: () => api.get<Exec[]>('/ai/executions'), enabled: user!.capabilities.manage_escalations })
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { if (q.data) setS(structuredClone(q.data.settings)) }, [q.data])
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (key: keyof Settings) => api.put('/settings', { key, value: s![key] }),
    onSuccess: (_, key) => { qc.invalidateQueries(); toast.success(`${humanize(key)} saved`, { description: key.startsWith('sla') || key.startsWith('urgency') ? 'All active SLAs were recalculated.' : undefined }) },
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
          <CardHeader title="Routing weights" icon={<Route />} subtitle="score = region + country + availability + expertise + priority fit − workload penalty" action={<SaveBtn k="routing_weights" />} />
          <CardBody className="grid grid-cols-3 gap-3">
            {Object.entries(s.routing_weights).map(([k, v]) => (
              <label key={k} className="space-y-1 text-[12px]"><span className="text-muted">{humanize(k)}</span><Input type="number" disabled={!lead} value={v} onChange={(e) => setS({ ...s, routing_weights: { ...s.routing_weights, [k]: num(e.target.value) } })} /></label>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="AI & automation" icon={<Bot />} action={<SaveBtn k="automation" />} />
          <CardBody className="space-y-3 text-[12.5px]">
            <div className="flex items-center justify-between"><span className="text-muted">AI provider</span><Badge tone={q.data!.ai.configured ? 'success' : 'neutral'}>{q.data!.ai.provider}</Badge></div>
            <div className="flex items-center justify-between"><span className="text-muted">Model</span><span className="mono">{q.data!.ai.model}</span></div>
            <div className="flex items-center justify-between"><span className="flex items-center gap-1 text-muted"><Mail className="size-3.5" /> Supplier messaging</span><Badge tone="warning">{q.data!.gateway.supplier_messaging}</Badge></div>
            <label className="flex items-center justify-between"><span className="text-muted">Auto-assign on ticket creation</span><input type="checkbox" className="accent-[#4F8CFF]" disabled={!lead} checked={s.automation.auto_assign_on_create} onChange={(e) => setS({ ...s, automation: { ...s.automation, auto_assign_on_create: e.target.checked } })} /></label>
            <label className="flex items-center justify-between gap-3"><span className="text-muted">AI confidence threshold (below → manual review)</span><Input className="w-24" type="number" step="0.05" min={0} max={1} disabled={!lead} value={s.automation.ai_confidence_threshold} onChange={(e) => setS({ ...s, automation: { ...s.automation, ai_confidence_threshold: num(e.target.value) } })} /></label>
          </CardBody>
        </Card>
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
