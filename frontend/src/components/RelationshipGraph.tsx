import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { cn } from '@/lib/utils'

export interface GNode { id: string; type: 'agency' | 'tboh' | 'ticket' | 'supplier' | 'conversation'; label: string; status?: string; intent?: string; title?: string; ref?: string; conv_type?: string }
export interface GEdge { source: string; target: string; kind?: string }

const COLS: GNode['type'][] = ['agency', 'tboh', 'ticket', 'supplier', 'conversation']
const COLOR: Record<GNode['type'], string> = { agency: '#2D7FE0', tboh: '#14A3B4', ticket: '#9AA5B4', supplier: '#F29A1F', conversation: '#7C5CE0' }
const TITLE: Record<GNode['type'], string> = { agency: 'Agency', tboh: 'TBOH', ticket: 'Tickets', supplier: 'Suppliers', conversation: 'Conversations' }
const STATUS_COLOR: Record<string, string> = { NEW: '#14A3B4', OPEN: '#2D7FE0', PENDING: '#9AA5B4', ESCALATED: '#7C5CE0', RESOLVED: '#1E9E63', CLOSED: '#8A94A3' }

/** Layered relationship explorer: Agency → TBOH → Tickets → Suppliers → Conversations. Hover to trace connections. */
export function RelationshipGraph({ nodes, edges }: { nodes: GNode[]; edges: GEdge[] }) {
  const nav = useNavigate()
  const [hover, setHover] = useState<string | null>(null)
  const ROW = 30
  const W = 1000
  const colX = (i: number) => 40 + i * ((W - 200) / (COLS.length - 1))
  const layout = useMemo(() => {
    // order tickets by tboh, suppliers/conversations by first connected ticket
    const byType: Record<string, GNode[]> = Object.fromEntries(COLS.map((c) => [c, nodes.filter((n) => n.type === c)]))
    const pos: Record<string, { x: number; y: number }> = {}
    const maxRows = Math.max(...COLS.map((c) => byType[c].length), 1)
    const H = maxRows * ROW + 50
    COLS.forEach((c, ci) => {
      const list = byType[c]
      const offset = (H - list.length * ROW) / 2
      list.forEach((n, i) => (pos[n.id] = { x: colX(ci), y: offset + i * ROW + ROW / 2 }))
    })
    return { pos, H }
  }, [nodes])
  const connected = useMemo(() => {
    if (!hover) return null
    const set = new Set([hover])
    // walk both directions
    let changed = true
    const dirEdges = edges.filter((e) => e.kind !== 'link')
    const down = (id: string) => dirEdges.filter((e) => e.source === id).map((e) => e.target)
    const up = (id: string) => dirEdges.filter((e) => e.target === id).map((e) => e.source)
    const frontierD = [hover]; const frontierU = [hover]
    while (changed) {
      changed = false
      for (const f of frontierD.splice(0)) for (const n of down(f)) if (!set.has(n)) { set.add(n); frontierD.push(n); changed = true }
      for (const f of frontierU.splice(0)) for (const n of up(f)) if (!set.has(n)) { set.add(n); frontierU.push(n); changed = true }
    }
    return set
  }, [hover, edges])

  if (!nodes.length) return null
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${layout.H + 20}`} className="min-w-[880px]" role="img" aria-label="Agency relationship graph">
        {COLS.map((c, i) => <text key={c} x={colX(i)} y={14} fill="#8A94A3" fontSize={10.5} fontWeight={600} letterSpacing="0.06em">{TITLE[c].toUpperCase()}</text>)}
        <g transform="translate(0,16)">
          {edges.map((e, i) => {
            const a = layout.pos[e.source]; const b = layout.pos[e.target]
            if (!a || !b) return null
            const active = connected ? connected.has(e.source) && connected.has(e.target) : false
            const mx = (a.x + b.x) / 2
            return <path key={i} d={`M${a.x + 6},${a.y} C${mx},${a.y} ${mx},${b.y} ${b.x - 6},${b.y}`} fill="none"
              stroke={e.kind === 'link' ? '#7C5CE0' : active ? '#2D7FE0' : '#DCE3EC'} strokeDasharray={e.kind === 'link' ? '3 3' : undefined}
              strokeWidth={active ? 1.6 : 1} opacity={connected && !active ? 0.25 : 1} />
          })}
          {nodes.map((n) => {
            const p = layout.pos[n.id]
            const dim = connected && !connected.has(n.id)
            const color = n.type === 'ticket' ? STATUS_COLOR[n.status ?? ''] ?? COLOR.ticket : COLOR[n.type]
            return (
              <g key={n.id} transform={`translate(${p.x},${p.y})`} opacity={dim ? 0.3 : 1} className={cn((n.type === 'ticket' || n.type === 'conversation') && 'cursor-pointer')}
                onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}
                onClick={() => n.type === 'ticket' ? nav(`/tickets/${n.ref}`) : n.type === 'conversation' ? nav(`/conversations/${n.ref}`) : undefined}>
                <circle r={n.type === 'agency' ? 7 : 5} fill={color} stroke="#FFFFFF" strokeWidth={2} />
                <text x={10} y={4} fill={hover === n.id ? '#1F2430' : '#4A5363'} fontSize={11.5} fontFamily={n.type === 'ticket' || n.type === 'tboh' ? 'JetBrains Mono Variable, monospace' : undefined}>
                  {n.label.length > 26 ? n.label.slice(0, 25) + '…' : n.label}
                </text>
                <title>{n.title ?? n.label}{n.status ? ` · ${n.status}` : ''}</title>
              </g>
            )
          })}
        </g>
      </svg>
    </div>
  )
}
