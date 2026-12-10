import { render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import type { ReactNode } from 'react'
import type { User } from '@/lib/types'

export function renderWithProviders(ui: ReactNode, route = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter></QueryClientProvider>)
}

export const makeUser = (role: User['role']): User => ({
  id: 'u1', name: 'Priya Sharma', email: 'p@x', role, agency: role === 'AGENCY' ? 'a1' : null, agency_name: role === 'AGENCY' ? 'Skyline Travels' : null,
  region: 'South Asia', countries: [], expertise: [], availability: 'AVAILABLE', max_workload: 10, seniority: 2, title: '',
  capabilities: {
    create_tickets: true, view_org_queue: role !== 'AGENCY', assign_tickets: role !== 'AGENCY', reassign_tickets: role !== 'AGENCY',
    initiate_escalation: role !== 'AGENCY', manage_escalations: role === 'ESCALATION_MANAGER' || role === 'LEAD',
    view_insights: role === 'AGENCY' ? 'none' : role === 'AGENT' ? 'limited' : 'full', manage_agents: role === 'LEAD',
    view_audit_logs: role === 'AGENCY' ? 'none' : role === 'AGENT' ? 'limited' : 'full', manage_settings: role === 'LEAD', view_conversations: role !== 'AGENCY',
  },
})
