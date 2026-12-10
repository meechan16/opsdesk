import { useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Building2, Search } from 'lucide-react'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency } from '@/lib/types'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { EmptyState, ErrorState, PageHeader, SkeletonRows } from '@/components/ui/misc'
import { Badge } from '@/components/ui/badge'
import { REGIONS } from '@/lib/constants'
import { fmtHours, fmtRelative } from '@/lib/utils'

export default function AgenciesPage() {
  const { user } = useAuth()
  const [search, setSearch] = useState('')
  const [region, setRegion] = useState('')
  const q = useQuery({ queryKey: ['agencies', search, region], queryFn: () => api.get<Agency[]>('/agencies', { search, region }) })
  if (user?.role === 'AGENCY' && user.agency) return <Navigate to={`/agencies/${user.agency}`} replace />
  return (
    <div className="space-y-4">
      <PageHeader title="Agencies" description="Agency memory: every interaction, booking reference, supplier and conversation, connected." />
      <Card>
        <div className="flex flex-wrap gap-2 border-b border-border p-3">
          <div className="relative w-full max-w-[280px]">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" />
            <Input aria-label="Search agencies" placeholder="Name, code, country…" value={search} onChange={(e) => setSearch(e.target.value)} className="pl-8" />
          </div>
          <Select aria-label="Region" className="w-[170px]" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">All regions</option>
            {REGIONS.map((r) => <option key={r}>{r}</option>)}
          </Select>
        </div>
        {q.isLoading ? <SkeletonRows /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : !q.data?.length ? <EmptyState icon={<Building2 />} title="No agencies found" /> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-[12.5px]">
              <thead><tr className="border-b border-border text-left text-[11px] uppercase tracking-wide text-subtle">
                {['Agency', 'Region', 'Contact', 'Total', 'Open', 'Avg resolution', 'Recent activity'].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {q.data.map((a) => (
                  <tr key={a.id} className="border-b border-border/50 last:border-0 hover:bg-surface-2/50">
                    <td className="px-4 py-3">
                      <Link to={`/agencies/${a.id}`} className="font-medium hover:text-accent">{a.name}</Link>
                      <div className="mono text-subtle">{a.agency_code} <Badge tone={a.tier === 'PLATINUM' ? 'violet' : a.tier === 'GOLD' ? 'warning' : 'neutral'} className="ml-1">{a.tier}</Badge></div>
                    </td>
                    <td className="px-4 text-muted">{a.region}<div className="text-subtle">{a.country}</div></td>
                    <td className="px-4 text-muted">{a.email}<div className="text-subtle">{a.phone}</div></td>
                    <td className="px-4 tabular-nums">{a.total_tickets}</td>
                    <td className="px-4 tabular-nums">{a.open_tickets > 0 ? <span className="text-warning">{a.open_tickets}</span> : 0}</td>
                    <td className="px-4 tabular-nums text-muted">{fmtHours(a.avg_resolution_hours)}</td>
                    <td className="px-4 text-subtle">{fmtRelative(a.last_activity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
