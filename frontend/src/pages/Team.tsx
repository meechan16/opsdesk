import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Clock, Route, Settings2, Users } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Assignment, ShiftNow, TeamMember } from '@/lib/types'
import { INTENTS, ROLE_LABEL, CATEGORIES } from '@/lib/constants'
import { Card, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/input'
import { Avatar, ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { AvailabilityDot } from '@/components/badges'
import { Link } from 'react-router-dom'
import { fmtRelative, humanize, cn } from '@/lib/utils'

export default function TeamPage() {
  const { user } = useAuth()
  const canManage = user!.capabilities.manage_agents
  const q = useQuery({ queryKey: ['team'], queryFn: () => api.get<TeamMember[]>('/team') })
  const hist = useQuery({ queryKey: ['routing-history'], queryFn: () => api.get<(Assignment & { ticket_number: string; ticket_id: string })[]>('/routing/history') })
  const [editing, setEditing] = useState<TeamMember | null>(null)
  return (
    <div className="space-y-4">
      <PageHeader title="Team & routing" description="Agent profiles feed the routing engine: region, supported countries, expertise, availability, shift hours and workload limits." />
      <Card>
        <CardHeader title="Operations team" icon={<Users />} subtitle={canManage ? 'As Operations Lead you can edit agent routing attributes.' : 'Read-only. Only the Operations Lead manages agents.'} />
        {q.isLoading ? <SkeletonRows /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1100px] text-[12.5px]">
              <thead><tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-subtle">
                {['Member', 'Role', 'Region / countries', 'Expertise', 'Availability', 'Shift (local)', 'Workload', 'Resolved 7d', ''].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {q.data!.map((m) => {
                  const pct = m.max_workload ? (m.active_tickets / m.max_workload) * 100 : 0
                  return (
                    <tr key={m.id} className="border-b border-border/50 last:border-0 hover:bg-surface-2/40">
                      <td className="px-4 py-3"><div className="flex items-center gap-2"><Avatar name={m.name} /><div><div className="font-medium">{m.name}</div><div className="text-[11px] text-subtle">{m.email}</div></div></div></td>
                      <td className="px-4"><Badge tone={m.role === 'LEAD' ? 'violet' : m.role === 'ESCALATION_MANAGER' ? 'warning' : 'neutral'}>{ROLE_LABEL[m.role]}</Badge><div className="mt-0.5 text-[11px] text-subtle">Seniority {m.seniority}</div></td>
                      <td className="px-4 text-muted">{m.region}<div className="text-[11px] text-subtle">{m.countries.join(', ') || '—'}</div></td>
                      <td className="px-4"><div className="flex max-w-[220px] flex-wrap gap-1">{m.expertise.length ? m.expertise.map((e) => <Badge key={e}>{humanize(e)}</Badge>) : <span className="text-subtle">—</span>}</div></td>
                      <td className="px-4"><span className="flex items-center gap-1.5"><AvailabilityDot value={m.availability} />{humanize(m.availability)}</span></td>
                      <td className="px-4"><ShiftCell s={m.shift_now} tz={m.timezone} /></td>
                      <td className="px-4">
                        {m.max_workload ? (
                          <div className="w-28"><div className="mb-1 text-[11.5px] tabular-nums text-muted">{m.active_tickets} / {m.max_workload}{m.breached_open ? <span className="text-danger"> · {m.breached_open} breached</span> : ''}</div>
                            <div className="h-1.5 rounded-full bg-surface-3/60"><div className={cn('h-full rounded-full', pct > 85 ? 'bg-danger' : pct > 60 ? 'bg-warning' : 'bg-accent')} style={{ width: `${Math.min(100, pct)}%` }} /></div></div>
                        ) : <span className="text-subtle">—</span>}
                      </td>
                      <td className="px-4 tabular-nums">{m.resolved_7d}</td>
                      <td className="px-4 text-right">{(canManage || m.id === user!.id) && m.role !== 'LEAD' && <Button size="sm" variant="ghost" onClick={() => setEditing(m)}><Settings2 /> Edit</Button>}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Routing & assignment history" icon={<Route />} subtitle="Every automatic and manual assignment with its explanation" />
        <div className="max-h-[420px] divide-y divide-border/50 overflow-y-auto">
          {hist.isLoading && <SkeletonRows />}
          {hist.data?.slice(0, 60).map((a) => (
            <div key={a.id} className="flex flex-wrap items-start gap-3 px-4 py-2.5 text-[12.5px]">
              <Link to={`/tickets/${a.ticket_id}`} className="mono text-accent hover:underline">{a.ticket_number}</Link>
              <Badge tone={a.method === 'AUTO' ? 'cyan' : a.method === 'ESCALATION' ? 'violet' : 'neutral'}>{humanize(a.method)}</Badge>
              <span>{a.previous_agent ? `${a.previous_agent.name} → ` : ''}<b>{a.new_agent?.name ?? 'Unassigned'}</b>{a.routing_score ? <span className="text-subtle"> · score {a.routing_score}</span> : null}</span>
              <span className="min-w-0 flex-1 truncate text-muted">{a.routing_reason.join(' · ')}</span>
              <span className="text-[11px] text-subtle">{fmtRelative(a.assigned_at)}</span>
            </div>
          ))}
        </div>
      </Card>
      <EditMemberDialog member={editing} onClose={() => setEditing(null)} lead={canManage} />
    </div>
  )
}

function ShiftCell({ s, tz }: { s: ShiftNow | null; tz: string }) {
  if (!s) return <span className="text-[11.5px] text-subtle">No window (always routable)</span>
  const tone = !s.on_shift ? 'neutral' : s.ending_soon ? 'warning' : 'success'
  const label = !s.on_shift ? 'Off shift' : s.ending_soon ? `Ends in ${s.minutes_left} min` : 'On shift'
  return (
    <div data-testid="shift-cell">
      <Badge tone={tone}><Clock className="size-3" /> {label}</Badge>
      <div className="mt-0.5 text-[11px] tabular-nums text-subtle">{s.window} · now {s.local_time}</div>
      <div className="text-[10.5px] text-subtle">{tz}</div>
    </div>
  )
}

function EditMemberDialog({ member, onClose, lead }: { member: TeamMember | null; onClose: () => void; lead: boolean }) {
  const qc = useQueryClient()
  const [v, setV] = useState<Partial<TeamMember>>({})
  const m = member ? { ...member, ...v } : null
  const save = useMutation({
    mutationFn: () => api.patch(`/team/${member!.id}`, lead ? v : { availability: v.availability }),
    onSuccess: () => { qc.invalidateQueries(); toast.success('Agent updated: routing uses the new values immediately'); setV({}); onClose() },
    onError: (e) => toast.error(e.message),
  })
  const toggleExp = (e: string) => setV({ ...v, expertise: m!.expertise.includes(e) ? m!.expertise.filter((x) => x !== e) : [...m!.expertise, e] })
  return (
    <Dialog open={!!member} onOpenChange={(o) => { if (!o) { setV({}); onClose() } }} title={`Edit ${member?.name ?? ''}`} description="Changes are audited."
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={save.isPending} disabled={!Object.keys(v).length} onClick={() => save.mutate()}>Save</Button></>}>
      {m && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Availability" htmlFor="tm-av"><Select id="tm-av" value={m.availability} onChange={(e) => setV({ ...v, availability: e.target.value })}>{['AVAILABLE', 'BUSY', 'AWAY', 'OFFLINE'].map((a) => <option key={a} value={a}>{humanize(a)}</option>)}</Select></Field>
            <Field label="Max workload" htmlFor="tm-mw"><Input id="tm-mw" type="number" min={0} max={50} disabled={!lead} value={m.max_workload} onChange={(e) => setV({ ...v, max_workload: Number(e.target.value) })} /></Field>
            <Field label="Region" htmlFor="tm-rg"><Input id="tm-rg" disabled={!lead} value={m.region} onChange={(e) => setV({ ...v, region: e.target.value })} /></Field>
            <Field label="Seniority (1-3)" htmlFor="tm-sn"><Input id="tm-sn" type="number" min={1} max={3} disabled={!lead} value={m.seniority} onChange={(e) => setV({ ...v, seniority: Number(e.target.value) })} /></Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Time zone (IANA)" htmlFor="tm-tz"><Input id="tm-tz" disabled={!lead} value={m.timezone} placeholder="Asia/Kolkata" onChange={(e) => setV({ ...v, timezone: e.target.value })} /></Field>
            <Field label="Shift start" htmlFor="tm-ss"><Input id="tm-ss" type="time" disabled={!lead} value={(m.shift_start ?? '').slice(0, 5)} onChange={(e) => setV({ ...v, shift_start: e.target.value || null })} /></Field>
            <Field label="Shift end" htmlFor="tm-se"><Input id="tm-se" type="time" disabled={!lead} value={(m.shift_end ?? '').slice(0, 5)} onChange={(e) => setV({ ...v, shift_end: e.target.value || null })} /></Field>
          </div>
          <p className="text-[11px] text-subtle">Outside this window the agent is not auto-assigned. End before start means an overnight shift; leave both empty for no window.</p>
          {lead && (
            <div>
              <div className="label mb-1.5">Expertise</div>
              <div className="flex flex-wrap gap-1.5">
                {[...INTENTS.map((i) => i.value), ...CATEGORIES].map((e) => (
                  <button key={e} type="button" onClick={() => toggleExp(e)} className={cn('rounded-md border px-2 py-1 text-[11.5px]', m.expertise.includes(e) ? 'border-accent/50 bg-accent/15 text-fg' : 'border-border text-muted hover:text-fg')}>{humanize(e)}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Dialog>
  )
}
