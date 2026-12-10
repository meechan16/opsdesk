import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  Activity, AlertOctagon, BarChart3, Building2, ChevronDown, LayoutDashboard, LogOut, MessagesSquare, ScrollText, Settings,
  Ticket, Users, Plus, Search, Timer,
} from 'lucide-react'
import * as DM from '@radix-ui/react-dropdown-menu'
import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '@/lib/auth'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { ROLE_LABEL } from '@/lib/constants'
import { Avatar } from '../ui/misc'
import { Button } from '../ui/button'
import { NewTicketDialog } from '@/pages/NewTicketDialog'
import { AvailabilityDot } from '../badges'
import { toast } from 'sonner'

interface NavItem { to: string; label: string; icon: ReactNode; show: boolean; badge?: number }

export function AppShell() {
  const { user, logout, refresh } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const [newOpen, setNewOpen] = useState(false)
  const [q, setQ] = useState('')
  const caps = user!.capabilities
  const staff = user!.role !== 'AGENCY'
  const { data: esc } = useQuery({
    queryKey: ['nav-escalations'],
    queryFn: () => api.get<{ count: number }>('/escalations', { status: 'OPEN,IN_REVIEW', page_size: 1 }),
    enabled: staff,
    refetchInterval: 30000,
  })

  const items: NavItem[] = [
    { to: '/dashboard', label: 'Overview', icon: <LayoutDashboard />, show: true },
    { to: '/tickets', label: 'Tickets', icon: <Ticket />, show: true },
    { to: '/agencies', label: staff ? 'Agencies' : 'Agency Profile', icon: <Building2 />, show: true },
    { to: '/conversations', label: 'Conversations', icon: <MessagesSquare />, show: caps.view_conversations },
    { to: '/escalations', label: 'Escalations', icon: <AlertOctagon />, show: staff, badge: esc?.count },
    { to: '/sla', label: 'SLA Monitor', icon: <Timer />, show: staff },
    { to: '/insights', label: 'Insights', icon: <BarChart3 />, show: caps.view_insights !== 'none' },
    { to: '/team', label: 'Team', icon: <Users />, show: staff },
    { to: '/audit', label: 'Audit Logs', icon: <ScrollText />, show: caps.view_audit_logs !== 'none' },
    { to: '/settings', label: 'Settings', icon: <Settings />, show: staff },
  ]

  const setAvailability = async (a: string) => {
    await api.patch('/auth/me', { availability: a })
    await refresh()
    toast.success(`Availability set to ${a.toLowerCase()}`)
  }

  return (
    <div className="flex h-full">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[228px] flex-col border-r border-border bg-sidebar md:flex">
        <div className="flex h-14 items-center gap-2.5 px-4">
          <img src="/favicon.svg" className="size-7" alt="" />
          <div className="leading-tight">
            <div className="text-[14px] font-semibold tracking-tight">OpsDesk</div>
            <div className="text-[10.5px] text-subtle">TBO Operations Command</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-2.5 py-2" aria-label="Main">
          {items.filter((i) => i.show).map((i) => (
            <NavLink key={i.to} to={i.to}
              className={({ isActive }) => cn('focus-ring group relative flex h-8.5 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium transition-colors [&_svg]:size-[17px]',
                isActive ? 'bg-accent/12 text-fg [&_svg]:text-accent' : 'text-muted hover:bg-surface hover:text-fg')}>
              {({ isActive }) => (
                <>
                  {isActive && <span className="absolute -left-2.5 top-1.5 bottom-1.5 w-[3px] rounded-r bg-accent" />}
                  {i.icon}
                  <span className="flex-1">{i.label}</span>
                  {!!i.badge && <span className="rounded-md bg-[#9b7cff]/20 px-1.5 text-[10.5px] font-semibold text-[#b9a4ff]">{i.badge}</span>}
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-border p-3">
          <div className="flex items-center gap-2 rounded-lg bg-surface/60 px-2.5 py-2 text-[11.5px] text-muted">
            <Activity className="size-3.5 text-success" />
            <span>AI engine: <span className="text-fg">online</span></span>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col md:pl-[228px]">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-border bg-bg/85 px-4 backdrop-blur md:px-6">
          <form className="relative max-w-md flex-1" onSubmit={(e) => { e.preventDefault(); nav(`/tickets?search=${encodeURIComponent(q)}`) }}>
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tickets in any language…" aria-label="Global search"
              className="focus-ring h-8.5 w-full rounded-lg border border-border bg-surface/70 pl-8 pr-3 text-[13px] placeholder:text-subtle" />
          </form>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="primary" onClick={() => setNewOpen(true)}><Plus /> New ticket</Button>
            <DM.Root>
              <DM.Trigger asChild>
                <button className="focus-ring flex items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-surface" aria-label="Account menu">
                  <Avatar name={user!.name} />
                  <div className="hidden text-left leading-tight lg:block">
                    <div className="text-[12.5px] font-medium">{user!.name}</div>
                    <div className="text-[11px] text-subtle">{user!.agency_name ?? ROLE_LABEL[user!.role]}</div>
                  </div>
                  <ChevronDown className="size-3.5 text-subtle" />
                </button>
              </DM.Trigger>
              <DM.Portal>
                <DM.Content align="end" sideOffset={6} className="card z-50 min-w-[220px] p-1.5 text-[13px]">
                  <div className="px-2 py-1.5">
                    <div className="font-medium">{user!.name}</div>
                    <div className="text-[11.5px] text-muted">{user!.email}</div>
                  </div>
                  {staff && (
                    <>
                      <DM.Separator className="my-1 h-px bg-border" />
                      <div className="label px-2 py-1">Availability</div>
                      {['AVAILABLE', 'BUSY', 'AWAY', 'OFFLINE'].map((a) => (
                        <DM.Item key={a} onSelect={() => setAvailability(a)} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 outline-none data-[highlighted]:bg-surface-2">
                          <AvailabilityDot value={a} /> {a.charAt(0) + a.slice(1).toLowerCase()} {user!.availability === a && <span className="ml-auto text-accent">✓</span>}
                        </DM.Item>
                      ))}
                    </>
                  )}
                  <DM.Separator className="my-1 h-px bg-border" />
                  <DM.Item onSelect={async () => { await logout(); nav('/login') }} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-danger outline-none data-[highlighted]:bg-danger/10">
                    <LogOut className="size-4" /> Sign out
                  </DM.Item>
                </DM.Content>
              </DM.Portal>
            </DM.Root>
          </div>
        </header>
        {/* mobile nav */}
        <nav className="flex gap-1 overflow-x-auto border-b border-border px-3 py-2 md:hidden">
          {items.filter((i) => i.show).map((i) => (
            <NavLink key={i.to} to={i.to} className={({ isActive }) => cn('whitespace-nowrap rounded-md px-2.5 py-1 text-[12px]', isActive ? 'bg-accent/15 text-fg' : 'text-muted')}>{i.label}</NavLink>
          ))}
        </nav>
        <main key={loc.pathname.split('/')[1]} className="min-w-0 flex-1 animate-fade-in px-4 py-5 md:px-6">
          <Outlet />
        </main>
      </div>
      <NewTicketDialog open={newOpen} onOpenChange={setNewOpen} />
    </div>
  )
}
