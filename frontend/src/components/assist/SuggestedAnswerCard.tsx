import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { BookOpenCheck, Copy, CornerDownLeft, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import type { SuggestedAnswer, TicketDetail } from '@/lib/types'
import { Card, CardBody, CardHeader } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { SkeletonRows } from '@/components/ui/misc'

export const INSERT_REPLY_EVENT = 'opsdesk:insert-reply'

/** Renders text with [OPS-12345] citations turned into links to the source tickets. */
function Cited({ text, sources }: { text: string; sources: SuggestedAnswer['sources'] }) {
  const byNum = Object.fromEntries(sources.map((s) => [s.ticket_number, s]))
  const parts = text.split(/(\[OPS-\d+(?:,\s*OPS-\d+)*\])/g)
  return (
    <>
      {parts.map((p, i) => {
        const m = p.match(/^\[(.*)\]$/)
        if (!m) return <Fragment key={i}>{p}</Fragment>
        return (
          <span key={i} className="whitespace-nowrap">
            [{m[1].split(/,\s*/).map((n, j) => (
              <Fragment key={n}>{j > 0 && ', '}{byNum[n] ? <Link to={`/tickets/${byNum[n].ticket_id}`} className="mono text-[11px] font-semibold text-accent hover:underline" title={byNum[n].title}>{n}</Link> : <span className="mono text-[11px]">{n}</span>}</Fragment>
            ))}]
          </span>
        )
      })}
    </>
  )
}

/** RAG: retrieves similar resolved tickets and drafts a reply grounded in them, with citations. */
export function SuggestedAnswerCard({ t }: { t: TicketDetail }) {
  const [d, setD] = useState<SuggestedAnswer | null>(null)
  const mut = useMutation({
    mutationFn: () => api.post<SuggestedAnswer>(`/tickets/${t.id}/suggested-answer`),
    onSuccess: setD,
    onError: (e) => toast.error(e.message),
  })
  const insert = () => {
    if (!d) return
    window.dispatchEvent(new CustomEvent(INSERT_REPLY_EVENT, { detail: { text: d.answer_plain, visibility: 'EXTERNAL_MESSAGE' } }))
    toast.success('Inserted into the reply box. Review it before sending.')
  }
  return (
    <Card data-testid="suggested-answer">
      <CardHeader title="Suggested answer" icon={<BookOpenCheck className="text-cyan" />} subtitle="Grounded in similar resolved tickets (RAG)"
        action={d && <Button size="sm" variant="ghost" onClick={() => mut.mutate()} loading={mut.isPending} aria-label="Regenerate"><RefreshCw /></Button>} />
      <CardBody className="space-y-3 text-[12.5px]">
        {!d && !mut.isPending && (
          <div className="space-y-2">
            <p className="text-muted">Find past cases like this one and draft a reply that cites how they were resolved.</p>
            <Button variant="primary" size="sm" onClick={() => mut.mutate()}><BookOpenCheck /> Find similar cases & draft</Button>
          </div>
        )}
        {mut.isPending && !d && <SkeletonRows rows={4} className="p-0" />}
        {d && d.sources.length === 0 && <p className="text-muted">No similar resolved cases yet. As tickets are resolved with a summary, they become sources for future answers.</p>}
        {d && d.sources.length > 0 && (
          <>
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <Badge tone="cyan">{d.stats}</Badge>
              <Badge tone={d.confidence >= 0.35 ? 'success' : 'warning'}>match {Math.round(d.confidence * 100)}%</Badge>
              <span className="text-subtle">via {d.provider === 'local-extractive' ? 'local retrieval + extractive draft' : `${d.provider} (${d.model})`}</span>
            </div>
            <div>
              <div className="label mb-1">What resolved similar cases</div>
              <ul className="space-y-1">{d.guidance.map((g) => <li key={g} className="leading-relaxed"><Cited text={g} sources={d.sources} /></li>)}</ul>
            </div>
            <div>
              <div className="label mb-1">Draft reply to the agency</div>
              <p className="whitespace-pre-wrap rounded-lg border border-border bg-bg/40 p-2.5 leading-relaxed" data-testid="suggested-answer-text"><Cited text={d.answer} sources={d.sources} /></p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="cta" onClick={insert}><CornerDownLeft /> Use as reply</Button>
                <Button size="sm" variant="ghost" onClick={() => { navigator.clipboard?.writeText(d.answer_plain); toast.success('Copied') }}><Copy /> Copy</Button>
              </div>
              <p className="mt-1 text-[10.5px] text-subtle">Citations are removed from the agency copy. Nothing is sent until you post it.</p>
            </div>
            <div>
              <div className="label mb-1">Sources</div>
              <ul className="space-y-1.5">
                {d.sources.map((s) => (
                  <li key={s.ticket_id} className="rounded-lg border border-border/70 px-2.5 py-1.5">
                    <div className="flex items-center gap-2"><Link to={`/tickets/${s.ticket_id}`} className="mono shrink-0 text-[11.5px] font-semibold text-accent hover:underline">{s.ticket_number}</Link>
                      <span className="truncate text-[12px]">{s.title}</span><span className="ml-auto shrink-0 text-[10.5px] tabular-nums text-subtle">{Math.round(s.score * 100)}%</span></div>
                    <div className="mt-0.5 text-[11.5px] text-muted">{s.resolution}</div>
                    {s.why.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{s.why.map((w) => <span key={w} className="rounded bg-surface-2 px-1.5 py-0.5 text-[10.5px] text-muted">{w}</span>)}</div>}
                  </li>
                ))}
              </ul>
            </div>
          </>
        )}
      </CardBody>
    </Card>
  )
}
