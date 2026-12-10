import type { HTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

export type Tone = 'neutral' | 'accent' | 'cyan' | 'success' | 'warning' | 'danger' | 'violet'

const tones: Record<Tone, string> = {
  neutral: 'bg-surface-3/70 text-muted border-border',
  accent: 'bg-accent/12 text-[#8fb4ff] border-accent/25',
  cyan: 'bg-cyan/10 text-cyan border-cyan/25',
  success: 'bg-success/10 text-success border-success/25',
  warning: 'bg-warning/10 text-warning border-warning/25',
  danger: 'bg-danger/12 text-danger border-danger/30',
  violet: 'bg-[#9b7cff]/12 text-[#b9a4ff] border-[#9b7cff]/25',
}

export function Badge({ tone = 'neutral', dot, className, children, ...p }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone; dot?: boolean }) {
  return (
    <span className={cn('inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-md border px-1.5 text-[11px] font-medium', tones[tone], className)} {...p}>
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  )
}
