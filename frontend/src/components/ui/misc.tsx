import { AlertTriangle, Inbox, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { Button } from './button'

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-md bg-surface-2', className)} />
}

export function SkeletonRows({ rows = 6, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn('space-y-2 p-4', className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}
    </div>
  )
}

export function EmptyState({ icon, title, description, action, className }: { icon?: ReactNode; title: string; description?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn('flex flex-col items-center justify-center px-6 py-12 text-center', className)}>
      <div className="mb-3 grid size-10 place-items-center rounded-2xl border border-border bg-surface-2 text-accent [&_svg]:size-5">{icon ?? <Inbox />}</div>
      <p className="text-[13px] font-medium">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[12.5px] text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div role="alert" className={cn('flex flex-col items-center justify-center px-6 py-10 text-center', className)}>
      <div className="mb-3 grid size-10 place-items-center rounded-xl border border-danger/30 bg-danger/10 text-danger"><AlertTriangle className="size-5" /></div>
      <p className="text-[13px] font-medium">Couldn't load this data</p>
      <p className="mt-1 max-w-sm text-[12.5px] text-muted">{msg}</p>
      {onRetry && <Button className="mt-4" size="sm" onClick={onRetry}><RefreshCw /> Retry</Button>}
    </div>
  )
}

export function PageHeader({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="brand-dot text-[24px] font-bold tracking-tight text-heading">{title}</h1>
        {description && <p className="mt-1 text-[13px] text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Stat({ label, value, hint, tone, icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'danger' | 'warning' | 'success' | 'accent'; icon?: ReactNode }) {
  const color = { danger: 'text-danger', warning: 'text-warning', success: 'text-success', accent: 'text-accent' }
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        {icon && <span className={cn('text-subtle [&_svg]:size-4', tone && color[tone])}>{icon}</span>}
      </div>
      <div className={cn('mt-2 text-[28px] font-bold tabular-nums tracking-tight text-heading', tone && color[tone])}>{value}</div>
      {hint && <div className="mt-0.5 text-[12px] text-muted">{hint}</div>}
    </div>
  )
}

export function Avatar({ name, size = 'md', className }: { name?: string | null; size?: 'sm' | 'md'; className?: string }) {
  const initials = (name ?? '?').split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase()
  const hue = [...(name ?? '')].reduce((a, c) => a + c.charCodeAt(0), 0) % 360
  return (
    <span className={cn('inline-grid shrink-0 place-items-center rounded-full font-semibold text-white', size === 'sm' ? 'size-5 text-[9px]' : 'size-7 text-[11px]', className)}
      style={{ background: `linear-gradient(135deg, hsl(${hue} 60% 52%), hsl(${(hue + 40) % 360} 60% 42%))` }} title={name ?? ''}>
      {initials}
    </span>
  )
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode; count?: number }[] }) {
  return (
    <div className="inline-flex rounded-full border border-border bg-white p-1" role="tablist">
      {items.map((i) => (
        <button key={i.value} role="tab" aria-selected={value === i.value} onClick={() => onChange(i.value)}
          className={cn('focus-ring flex h-7 items-center gap-1.5 rounded-full px-3.5 text-[12.5px] font-medium transition-colors', value === i.value ? 'bg-accent text-white shadow-[0_4px_12px_-6px_rgba(45,127,224,0.8)]' : 'text-muted hover:text-accent')}>
          {i.label}
          {i.count !== undefined && <span className={cn('rounded-full px-1.5 text-[10.5px] tabular-nums', value === i.value ? 'bg-white/25 text-white' : 'bg-surface-2 text-muted')}>{i.count}</span>}
        </button>
      ))}
    </div>
  )
}
