import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Building2, Crown, Headset, ShieldAlert } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/input'
import { ROLE_LABEL } from '@/lib/constants'
import { cn } from '@/lib/utils'

const schema = z.object({ email: z.string().email('Enter a valid email'), password: z.string().min(1, 'Password is required') })
type FormValues = z.infer<typeof schema>
interface DemoAccount { email: string; name: string; role: string; agency: string | null; password: string }

const ROLE_ICON: Record<string, React.ReactNode> = { AGENT: <Headset />, ESCALATION_MANAGER: <ShieldAlert />, LEAD: <Crown />, AGENCY: <Building2 /> }

export default function LoginPage() {
  const { user, login } = useAuth()
  const nav = useNavigate()
  const loc = useLocation() as { state?: { from?: string } }
  const [error, setError] = useState<string | null>(null)
  const { data: demo } = useQuery({ queryKey: ['demo-accounts'], queryFn: () => api.get<DemoAccount[]>('/auth/demo-accounts') })
  const form = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { email: '', password: '' } })

  if (user) return <Navigate to={loc.state?.from ?? '/dashboard'} replace />

  const onSubmit = async (v: FormValues) => {
    setError(null)
    try {
      await login(v.email, v.password)
      nav(loc.state?.from ?? '/dashboard', { replace: true })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign-in failed')
    }
  }

  return (
    <div className="relative grid min-h-full place-items-center overflow-hidden px-4 py-10">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(60%_50%_at_50%_0%,rgba(79,140,255,0.14),transparent_70%)]" />
      <div className="relative grid w-full max-w-[920px] gap-6 md:grid-cols-[1fr_1.05fr]">
        <div className="flex flex-col justify-center">
          <div className="mb-6 flex items-center gap-3">
            <img src="/favicon.svg" className="size-10" alt="" />
            <div>
              <div className="text-xl font-semibold tracking-tight">OpsDesk</div>
              <div className="text-[12.5px] text-muted">AI-native operations command center</div>
            </div>
          </div>
          <h1 className="text-[26px] font-semibold leading-tight tracking-tight">From isolated tickets to<br /><span className="bg-gradient-to-r from-accent to-cyan bg-clip-text text-transparent">connected, intelligent operations.</span></h1>
          <p className="mt-3 max-w-sm text-[13.5px] leading-relaxed text-muted">Agency memory, travel-aware SLAs, explainable routing and supplier coordination, in one place.</p>
        </div>

        <div className="card p-6">
          <h2 className="text-[15px] font-semibold">Sign in</h2>
          <p className="mt-1 text-[12.5px] text-muted">Use a seeded demo account below or enter credentials.</p>
          <form className="mt-5 space-y-3.5" onSubmit={form.handleSubmit(onSubmit)} noValidate>
            <Field label="Email" htmlFor="email" error={form.formState.errors.email?.message}>
              <Input id="email" type="email" autoComplete="username" {...form.register('email')} />
            </Field>
            <Field label="Password" htmlFor="password" error={form.formState.errors.password?.message}>
              <Input id="password" type="password" autoComplete="current-password" {...form.register('password')} />
            </Field>
            {error && <div role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-[12.5px] text-danger">{error}</div>}
            <Button type="submit" variant="primary" className="w-full" size="lg" loading={form.formState.isSubmitting}>Sign in <ArrowRight /></Button>
          </form>
          {!!demo?.length && (
            <div className="mt-6">
              <div className="label mb-2">Demo accounts · password demo1234</div>
              <div className="grid gap-1.5">
                {demo.map((d) => (
                  <button key={d.email} type="button" onClick={() => onSubmit({ email: d.email, password: d.password })}
                    className={cn('focus-ring group flex items-center gap-3 rounded-lg border border-border bg-surface-2/50 px-3 py-2 text-left transition-colors hover:border-accent/50 hover:bg-surface-2')}>
                    <span className="grid size-7 place-items-center rounded-md bg-bg/70 text-muted group-hover:text-accent [&_svg]:size-4">{ROLE_ICON[d.role]}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12.5px] font-medium">{d.name}</span>
                      <span className="block truncate text-[11px] text-subtle">{d.agency ?? ROLE_LABEL[d.role]} · {d.email}</span>
                    </span>
                    <ArrowRight className="size-3.5 text-subtle opacity-0 transition-opacity group-hover:opacity-100" />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
