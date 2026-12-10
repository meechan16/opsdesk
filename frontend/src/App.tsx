import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useAuth } from './lib/auth'
import { AppShell } from './components/layout/AppShell'
import LoginPage from './pages/Login'
import DashboardPage from './pages/Dashboard'
import TicketsPage from './pages/Tickets'
import TicketDetailPage from './pages/TicketDetail'
import AgenciesPage from './pages/Agencies'
import AgencyDetailPage from './pages/AgencyDetail'
import ConversationsPage from './pages/Conversations'
import EscalationsPage from './pages/Escalations'
import SLAPage from './pages/SLA'
import InsightsPage from './pages/Insights'
import TeamPage from './pages/Team'
import AuditPage from './pages/Audit'
import SettingsPage from './pages/Settings'
import PortalPage from './pages/Portal'
import { EmptyState } from './components/ui/misc'
import type { ReactNode } from 'react'

function Protected({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading)
    return (
      <div className="grid h-full place-items-center text-muted" aria-busy="true">
        <Loader2 className="size-5 animate-spin" />
      </div>
    )
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />
  return <>{children}</>
}

function StaffOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  if (user?.role === 'AGENCY') return <EmptyState title="Not available for agency accounts" description="This area is restricted to TBO operations staff." />
  return <>{children}</>
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/portal/:token" element={<PortalPage />} />
      <Route element={<Protected><AppShell /></Protected>}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/tickets" element={<TicketsPage />} />
        <Route path="/tickets/:id" element={<TicketDetailPage />} />
        <Route path="/agencies" element={<AgenciesPage />} />
        <Route path="/agencies/:id" element={<AgencyDetailPage />} />
        <Route path="/conversations" element={<StaffOnly><ConversationsPage /></StaffOnly>} />
        <Route path="/conversations/:id" element={<StaffOnly><ConversationsPage /></StaffOnly>} />
        <Route path="/escalations" element={<StaffOnly><EscalationsPage /></StaffOnly>} />
        <Route path="/sla" element={<StaffOnly><SLAPage /></StaffOnly>} />
        <Route path="/routing" element={<Navigate to="/team" replace />} />
        <Route path="/insights" element={<StaffOnly><InsightsPage /></StaffOnly>} />
        <Route path="/team" element={<StaffOnly><TeamPage /></StaffOnly>} />
        <Route path="/audit" element={<StaffOnly><AuditPage /></StaffOnly>} />
        <Route path="/settings" element={<StaffOnly><SettingsPage /></StaffOnly>} />
        <Route path="*" element={<EmptyState title="Page not found" description="The page you requested does not exist." />} />
      </Route>
    </Routes>
  )
}
