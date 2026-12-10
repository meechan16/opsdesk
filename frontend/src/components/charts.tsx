import type { ReactNode } from 'react'
import { format, parseISO } from 'date-fns'

export const C = {
  accent: '#2D7FE0',
  cyan: '#14A3B4',
  success: '#1E9E63',
  warning: '#F29A1F',
  danger: '#E04452',
  violet: '#7C5CE0',
  orange: '#F26B21',
  grid: '#E8EDF3',
  axis: '#8A94A3',
}
export const SERIES = [C.accent, C.orange, C.cyan, C.violet, C.success, C.warning, C.danger, '#8DB8F0']
export const PRIORITY_COLOR: Record<string, string> = { LOW: '#8A94A3', MEDIUM: C.accent, HIGH: C.warning, CRITICAL: C.danger }

export const axisProps = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const

export function ChartTooltip({ active, payload, label, unit }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: ReactNode; unit?: string }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-xl border border-border bg-white px-3 py-2 text-[12px] shadow-[0_12px_30px_-12px_rgba(16,24,40,0.25)]">
      <div className="mb-1 font-medium text-fg">{typeof label === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(label) ? format(parseISO(label), 'EEE dd MMM') : label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-muted">
          <span className="size-2 rounded-sm" style={{ background: p.color }} />
          <span>{p.name}</span>
          <span className="ml-auto pl-4 font-medium tabular-nums text-fg">{p.value ?? '—'}{unit ?? ''}</span>
        </div>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="flex flex-wrap gap-3 text-[11.5px] text-muted">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: i.color }} />{i.label}</span>
      ))}
    </div>
  )
}

export function BarList({ rows, color = C.accent, onClick, max }: { rows: { label: ReactNode; value: number; sub?: ReactNode; key: string }[]; color?: string; onClick?: (key: string) => void; max?: number }) {
  const m = max ?? Math.max(1, ...rows.map((r) => r.value))
  return (
    <div className="space-y-2">
      {rows.map((r) => (
        <button key={r.key} type="button" disabled={!onClick} onClick={() => onClick?.(r.key)} className="group block w-full text-left disabled:cursor-default">
          <div className="mb-1 flex items-center justify-between gap-2 text-[12px]">
            <span className="truncate text-fg/90 group-enabled:group-hover:text-fg">{r.label}</span>
            <span className="shrink-0 tabular-nums text-muted">{r.value}{r.sub}</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
            <div className="h-full rounded-full transition-all" style={{ width: `${(r.value / m) * 100}%`, background: color }} />
          </div>
        </button>
      ))}
    </div>
  )
}
