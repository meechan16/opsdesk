import { screen, waitFor, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import { renderWithProviders, makeUser } from './utils'
import type { TicketListItem } from '@/lib/types'

const apiGet = vi.fn()
const apiPost = vi.fn()
vi.mock('@/lib/api', async (orig) => ({ ...(await orig<typeof import('@/lib/api')>()), api: { get: (...a: unknown[]) => apiGet(...a), post: (...a: unknown[]) => apiPost(...a), patch: vi.fn(), put: vi.fn(), del: vi.fn() } }))
let currentUser = makeUser('AGENT')
vi.mock('@/lib/auth', () => ({ useAuth: () => ({ user: currentUser, loading: false, login: vi.fn(), logout: vi.fn(), refresh: vi.fn() }), isStaff: () => true }))

import { AppShell } from '@/components/layout/AppShell'
import TicketsPage from '@/pages/Tickets'
import { NewTicketDialog } from '@/pages/NewTicketDialog'
import { TicketTable } from '@/components/TicketTable'
import { ErrorState } from '@/components/ui/misc'
import EscalationsPage from '@/pages/Escalations'

const ticket = (over: Partial<TicketListItem> = {}): TicketListItem => ({
  id: 't1', ticket_number: 'OPS-10101', title: 'Refund not received', agency: 'a1', agency_name: 'Skyline Travels', agency_region: 'South Asia', tboh: 'TBOH-78291',
  category: 'PAYMENT', intent: 'REFUND_DELAY', priority: 'HIGH', status: 'OPEN', classification_status: 'AI_CONFIRMED', assigned_agent: null, supplier: null, supplier_name: null,
  checkin_date: null, lcd: null, created_at: new Date().toISOString(), updated_at: new Date().toISOString(), resolved_at: null, sla_status: 'AT_RISK', travel_urgency: 'HIGH', risk_score: 80, resolution_deadline: null, ...over,
})

beforeEach(() => { apiGet.mockReset(); apiPost.mockReset(); apiGet.mockResolvedValue({ count: 0, results: [], next: null, previous: null }) })

describe('navigation & role-specific UI', () => {
  it('shows full navigation for staff', () => {
    currentUser = makeUser('LEAD')
    renderWithProviders(<Routes><Route element={<AppShell />}><Route path="/" element={<div />} /></Route></Routes>)
    const nav = screen.getByRole('navigation', { name: 'Main' })
    for (const l of ['Overview', 'Tickets', 'Agencies', 'Conversations', 'Escalations', 'Insights', 'Team', 'Audit Logs', 'Settings']) expect(nav).toHaveTextContent(l)
  })
  it('hides operations modules for agency users', () => {
    currentUser = makeUser('AGENCY')
    renderWithProviders(<Routes><Route element={<AppShell />}><Route path="/" element={<div />} /></Route></Routes>)
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(nav).not.toHaveTextContent('Escalations')
    expect(nav).not.toHaveTextContent('Audit Logs')
    expect(nav).toHaveTextContent('Agency Profile')
  })
  it('agents cannot manage escalations', async () => {
    currentUser = makeUser('AGENT')
    apiGet.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 'e1', ticket: 't1', ticket_number: 'OPS-1', ticket_title: 'x', ticket_status: 'ESCALATED', ticket_priority: 'HIGH', agency_name: 'A', reason: 'SLA_BREACH', reason_label: 'SLA breach', details: '', escalated_by: null, previous_owner: null, assigned_manager: null, current_owner: null, status: 'OPEN', resolution_notes: '', created_at: new Date().toISOString(), resolved_at: null, sla_status: 'BREACHED', travel_urgency: 'HIGH', checkin_date: null }] })
    renderWithProviders(<EscalationsPage />)
    await screen.findByText('OPS-1')
    expect(screen.queryByRole('button', { name: 'Resolve' })).not.toBeInTheDocument()
  })
})

describe('ticket list', () => {
  it('renders tickets and shows loading then data', async () => {
    currentUser = makeUser('AGENT')
    apiGet.mockImplementation((path: string) => Promise.resolve(path === '/tickets' ? { count: 1, next: null, previous: null, results: [ticket()] } : []))
    renderWithProviders(<TicketsPage />, '/tickets')
    expect(screen.getByLabelText('Loading')).toBeInTheDocument()
    expect(await screen.findByText('OPS-10101')).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'Unassigned' })).toBeInTheDocument()
  })
  it('passes filters to the API', async () => {
    currentUser = makeUser('AGENT')
    apiGet.mockImplementation((path: string) => Promise.resolve(path === '/tickets' ? { count: 0, next: null, previous: null, results: [] } : []))
    renderWithProviders(<TicketsPage />, '/tickets')
    await screen.findByText('No tickets match these filters')
    fireEvent.change(screen.getByLabelText('Priority filter'), { target: { value: 'CRITICAL' } })
    await waitFor(() => expect(apiGet).toHaveBeenCalledWith('/tickets', expect.objectContaining({ priority: 'CRITICAL' })))
  })
  it('renders detail-row badges', () => {
    renderWithProviders(<TicketTable tickets={[ticket({ priority: 'CRITICAL', sla_status: 'BREACHED' })]} />)
    expect(screen.getByText('Critical')).toBeInTheDocument()
    expect(screen.getByText('Breached')).toBeInTheDocument()
  })
})

describe('ticket creation form', () => {
  it('validates required fields and TBOH format', async () => {
    currentUser = makeUser('AGENT')
    apiGet.mockResolvedValue([])
    renderWithProviders(<NewTicketDialog open onOpenChange={() => {}} />)
    await userEvent.type(screen.getByLabelText('TBOH (booking reference)'), '12345')
    await userEvent.click(screen.getByRole('button', { name: 'Create ticket' }))
    expect(await screen.findByText('Format: TBOH-78291')).toBeInTheDocument()
    expect(screen.getByText('Title must be at least 5 characters')).toBeInTheDocument()
    expect(apiPost).not.toHaveBeenCalled()
  })
  it('shows AI suggestion with confidence', async () => {
    currentUser = makeUser('AGENT')
    apiGet.mockResolvedValue([])
    apiPost.mockResolvedValue({ category: 'PAYMENT', intent: 'REFUND_DELAY', priority: 'HIGH', confidence: 0.91, reasoning: 'Matched refund', provider: 'local-rules', needs_review: false, threshold: 0.6 })
    renderWithProviders(<NewTicketDialog open onOpenChange={() => {}} />)
    await userEvent.type(screen.getByLabelText('Title'), 'Refund not received')
    await userEvent.click(screen.getByRole('button', { name: 'Suggest with AI' }))
    expect(await screen.findByTestId('ai-suggestion')).toHaveTextContent('91% confidence')
    expect((screen.getByLabelText('Intent') as HTMLSelectElement).value).toBe('REFUND_DELAY')
  })
})

describe('error state', () => {
  it('shows message and retry', async () => {
    const retry = vi.fn()
    renderWithProviders(<ErrorState error={new Error('Backend down')} onRetry={retry} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Backend down')
    await userEvent.click(screen.getByRole('button', { name: /Retry/ }))
    expect(retry).toHaveBeenCalled()
  })
})
