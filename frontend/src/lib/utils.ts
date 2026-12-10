import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { format, formatDistanceToNowStrict, isValid, parseISO } from 'date-fns'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const d = (v: string | Date | null | undefined) => {
  if (!v) return null
  const x = typeof v === 'string' ? parseISO(v) : v
  return isValid(x) ? x : null
}

export const fmtDateTime = (v?: string | null) => {
  const x = d(v)
  return x ? format(x, 'dd MMM, HH:mm') : '—'
}
export const fmtDate = (v?: string | null) => {
  const x = d(v)
  return x ? format(x, 'dd MMM yyyy') : '—'
}
export const fmtRelative = (v?: string | null) => {
  const x = d(v)
  if (!x) return '—'
  const s = formatDistanceToNowStrict(x, { addSuffix: true })
  return s
}
export const hoursUntil = (v?: string | null) => {
  const x = d(v)
  return x ? (x.getTime() - Date.now()) / 36e5 : null
}
export const fmtHours = (h: number | null | undefined) => {
  if (h === null || h === undefined) return '—'
  if (Math.abs(h) < 1) return `${Math.round(h * 60)}m`
  if (Math.abs(h) < 48) return `${h.toFixed(1)}h`
  return `${(h / 24).toFixed(1)}d`
}

export const humanize = (s?: string | null) =>
  s ? s.toLowerCase().replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()) : '—'

export const toLocalInput = (iso?: string | null) => {
  const x = d(iso)
  return x ? format(x, "yyyy-MM-dd'T'HH:mm") : ''
}
