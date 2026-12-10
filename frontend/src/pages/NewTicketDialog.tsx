import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Sparkles, Wand2 } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Agency, Supplier, TicketDetail } from '@/lib/types'
import { CATEGORIES, INTENTS, PRIORITIES, intentLabel } from '@/lib/constants'
import { Dialog } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { humanize } from '@/lib/utils'

const schema = z
  .object({
    title: z.string().trim().min(5, 'Title must be at least 5 characters').max(200),
    description: z.string().trim().min(10, 'Describe the issue (10+ characters)'),
    agency: z.string().optional(),
    tboh: z.string().trim().regex(/^TBOH-\d{4,10}$/, 'Format: TBOH-78291'),
    supplier: z.string().optional(),
    category: z.string().optional(),
    intent: z.string().optional(),
    priority: z.string().optional(),
    checkin_date: z.string().optional(),
    lcd: z.string().optional(),
  })
  .refine((v) => !v.lcd || !v.checkin_date || v.lcd <= v.checkin_date, { message: 'LCD cannot be after check-in', path: ['lcd'] })

type FormValues = z.infer<typeof schema>
interface Classification { category: string; intent: string; priority: string; confidence: number; reasoning: string; provider: string; needs_review: boolean; threshold: number }

export function NewTicketDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const { user } = useAuth()
  const staff = user?.role !== 'AGENCY'
  const nav = useNavigate()
  const qc = useQueryClient()
  const [ai, setAi] = useState<Classification | null>(null)
  const agencies = useQuery({ queryKey: ['agencies'], queryFn: () => api.get<Agency[]>('/agencies'), enabled: open && staff })
  const suppliers = useQuery({ queryKey: ['suppliers'], queryFn: () => api.get<Supplier[]>('/suppliers'), enabled: open && staff })
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { title: '', description: '', tboh: '', category: '', intent: '', priority: '', agency: '', supplier: '', checkin_date: '', lcd: '' } })
  const { register, handleSubmit, formState, setValue, watch, reset, setError } = form

  useEffect(() => {
    if (!open) { reset(); setAi(null) }
  }, [open, reset])

  const classify = useMutation({
    mutationFn: () => api.post<Classification>('/ai/classify', { title: watch('title'), description: watch('description') }),
    onSuccess: (r) => {
      setAi(r)
      setValue('category', r.category)
      setValue('intent', r.intent)
      setValue('priority', r.priority)
    },
    onError: (e) => toast.error(e.message),
  })

  const create = useMutation({
    mutationFn: (v: FormValues) => {
      const body: Record<string, unknown> = {
        title: v.title, description: v.description, tboh: v.tboh.toUpperCase(),
        category: v.category || undefined, intent: v.intent || undefined, priority: v.priority || undefined,
        supplier: v.supplier || null,
        checkin_date: v.checkin_date ? new Date(v.checkin_date).toISOString() : null,
        lcd: v.lcd ? new Date(v.lcd).toISOString() : null,
        auto_classify: !v.intent || !v.category || !v.priority,
      }
      if (staff) body.agency = v.agency
      return api.post<TicketDetail>('/tickets', body)
    },
    onSuccess: (t) => {
      qc.invalidateQueries()
      onOpenChange(false)
      toast.success(`${t.ticket_number} created`, {
        description: [t.assigned_agent ? `Routed to ${t.assigned_agent.name}` : 'Awaiting assignment', t.sla ? `SLA ${humanize(t.sla.sla_status).toLowerCase()}` : null].filter(Boolean).join(' · '),
      })
      nav(`/tickets/${t.id}`)
    },
    onError: (e) => toast.error('Could not create ticket', { description: e.message }),
  })

  const onSubmit = (v: FormValues) => {
    if (staff && !v.agency) { setError('agency', { message: 'Select an agency' }); return }
    create.mutate(v)
  }
  const canClassify = (watch('title')?.length ?? 0) + (watch('description')?.length ?? 0) > 8

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New ticket" className="w-[min(720px,96vw)]"
      description="OpsDesk classifies intent, links related tickets by TBOH, computes a travel-aware SLA and routes the ticket on submission."
      footer={<>
        <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant="primary" loading={create.isPending} onClick={handleSubmit(onSubmit)}>Create ticket</Button>
      </>}>
      <form className="grid grid-cols-2 gap-3.5" onSubmit={handleSubmit(onSubmit)} noValidate aria-label="New ticket form">
        <Field label="Title" htmlFor="nt-title" error={formState.errors.title?.message} className="col-span-2">
          <Input id="nt-title" placeholder="e.g. Refund not received for cancelled booking" {...register('title')} />
        </Field>
        <Field label="Description" htmlFor="nt-desc" error={formState.errors.description?.message} className="col-span-2">
          <Textarea id="nt-desc" placeholder="What happened, booking details, what the agency needs…" {...register('description')} />
        </Field>
        {staff && (
          <Field label="Agency" htmlFor="nt-agency" error={formState.errors.agency?.message}>
            <Select id="nt-agency" {...register('agency')}>
              <option value="">Select agency…</option>
              {agencies.data?.map((a) => <option key={a.id} value={a.id}>{a.name} · {a.country}</option>)}
            </Select>
          </Field>
        )}
        <Field label="TBOH (booking reference)" htmlFor="nt-tboh" error={formState.errors.tboh?.message} hint="Multiple tickets can share one TBOH">
          <Input id="nt-tboh" placeholder="TBOH-78291" className="mono uppercase" {...register('tboh')} />
        </Field>
        {staff && (
          <Field label="Supplier (if applicable)" htmlFor="nt-supplier">
            <Select id="nt-supplier" {...register('supplier')}>
              <option value="">None</option>
              {suppliers.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Check-in date" htmlFor="nt-checkin">
          <Input id="nt-checkin" type="datetime-local" {...register('checkin_date')} />
        </Field>
        <Field label="Last cancellation date (LCD)" htmlFor="nt-lcd" error={formState.errors.lcd?.message}>
          <Input id="nt-lcd" type="datetime-local" {...register('lcd')} />
        </Field>

        <div className="col-span-2 rounded-xl border border-border bg-bg/40 p-3.5">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[12.5px] font-medium"><Sparkles className="size-4 text-cyan" /> Classification</div>
            <Button type="button" size="sm" variant="secondary" disabled={!canClassify} loading={classify.isPending} onClick={() => classify.mutate()}><Wand2 /> Suggest with AI</Button>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Category" htmlFor="nt-cat">
              <Select id="nt-cat" {...register('category')}>
                <option value="">Let AI decide</option>
                {CATEGORIES.map((c) => <option key={c} value={c}>{humanize(c)}</option>)}
              </Select>
            </Field>
            <Field label="Intent" htmlFor="nt-intent">
              <Select id="nt-intent" {...register('intent')}>
                <option value="">Let AI decide</option>
                {INTENTS.map((i) => <option key={i.value} value={i.value}>{i.label}</option>)}
              </Select>
            </Field>
            <Field label="Priority" htmlFor="nt-prio">
              <Select id="nt-prio" {...register('priority')}>
                <option value="">Let AI decide</option>
                {PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
              </Select>
            </Field>
          </div>
          {ai && (
            <div className="mt-3 rounded-lg border border-cyan/20 bg-cyan/5 px-3 py-2.5 text-[12.5px]" data-testid="ai-suggestion">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium">{intentLabel(ai.intent)}</span>
                <Badge tone={ai.needs_review ? 'warning' : 'success'}>{Math.round(ai.confidence * 100)}% confidence</Badge>
                {ai.needs_review && <Badge tone="warning">Below {Math.round(ai.threshold * 100)}% · review manually</Badge>}
                <span className="ml-auto text-[11px] text-subtle">via {ai.provider}</span>
              </div>
              <p className="mt-1 text-muted">{ai.reasoning}</p>
            </div>
          )}
        </div>
      </form>
    </Dialog>
  )
}
