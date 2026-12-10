import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CalendarClock, Flame, PauseCircle, RefreshCw, ShieldCheck, Timer } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { TicketListItem } from '@/lib/types'
import { Card, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, PageHeader, Skeleton, SkeletonRows, Stat } from '@/components/ui/misc'
import { TicketTable } from '@/components/TicketTable'

interface Overview {
  counts: Record<string, number>
  urgency: Record<string, number>
  compliance_30d: number | null
  escalation_recommended: number
  upcoming_checkins: TicketListItem[]
  upcoming_lcd: TicketListItem[]
}

export default function SLAPage() {
  const qc = useQueryClient()
  const ov = useQuery({ queryKey: ['sla-overview'], queryFn: () => api.get<Overview>('/sla/overview'), refetchInterval: 60000 })
  const risk = useQuery({ queryKey: ['sla-at-risk'], queryFn: () => api.get<TicketListItem[]>('/sla/at-risk') })
  const breached = useQuery({ queryKey: ['sla-breached'], queryFn: () => api.get<TicketListItem[]>('/sla/breached') })
  const recalc = useMutation({ mutationFn: () => api.post<{ recalculated: number }>('/sla/recalculate'), onSuccess: (r) => { qc.invalidateQueries(); toast.success(`Recalculated ${r.recalculated} active tickets`) }, onError: (e) => toast.error(e.message) })
  const o = ov.data
  return (
    <div className="space-y-4">
      <PageHeader title="Travel-aware SLA monitor" description="Deadlines combine priority targets with check-in and last-cancellation proximity. Default targets are demo values, configurable in Settings."
        actions={<Button loading={recalc.isPending} onClick={() => recalc.mutate()}><RefreshCw /> Recalculate now</Button>} />
      {ov.isError ? <Card><ErrorState error={ov.error} onRetry={() => ov.refetch()} /></Card> : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {!o ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[104px]" />) : (
            <>
              <Stat label="At risk" value={o.counts.AT_RISK} tone="warning" icon={<AlertTriangle />} />
              <Stat label="Breached" value={o.counts.BREACHED} tone="danger" icon={<Flame />} />
              <Stat label="On track" value={o.counts.ON_TRACK} tone="success" icon={<ShieldCheck />} />
              <Stat label="Paused (pending)" value={o.counts.PAUSED} icon={<PauseCircle />} />
              <Stat label="Compliance · 30d" value={o.compliance_30d != null ? `${o.compliance_30d}%` : '—'} tone="accent" icon={<Timer />} />
              <Stat label="Escalation advised" value={o.escalation_recommended} icon={<CalendarClock />} hint={`${o.urgency.CRITICAL} critical · ${o.urgency.HIGH} high urgency`} />
            </>
          )}
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="At-risk tickets" icon={<AlertTriangle className="text-warning" />} subtitle="Travel urgency or < 20% SLA remaining" />
          {risk.isLoading ? <SkeletonRows /> : risk.data?.length ? <TicketTable tickets={risk.data} compact columns={['checkin', 'sla', 'agent']} /> : <EmptyState title="Nothing at risk" />}
        </Card>
        <Card>
          <CardHeader title="Breached tickets" icon={<Flame className="text-danger" />} subtitle="Open and past first-response or resolution target" />
          {breached.isLoading ? <SkeletonRows /> : breached.data?.length ? <TicketTable tickets={breached.data} compact columns={['checkin', 'sla', 'agent']} /> : <EmptyState title="No breaches" />}
        </Card>
        <Card>
          <CardHeader title="Upcoming check-ins · next 72h" icon={<CalendarClock />} />
          {!o ? <SkeletonRows /> : o.upcoming_checkins.length ? <TicketTable tickets={o.upcoming_checkins} compact columns={['agency', 'checkin', 'sla']} /> : <EmptyState title="No upcoming check-ins on open tickets" />}
        </Card>
        <Card>
          <CardHeader title="Upcoming LCD deadlines · next 72h" icon={<Timer />} />
          {!o ? <SkeletonRows /> : o.upcoming_lcd.length ? <TicketTable tickets={o.upcoming_lcd} compact columns={['agency', 'checkin', 'sla']} /> : <EmptyState title="No upcoming LCDs on open tickets" />}
        </Card>
      </div>
    </div>
  )
}
