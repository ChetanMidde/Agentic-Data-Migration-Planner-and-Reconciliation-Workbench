import { useState, type ReactNode } from 'react'
import {
  Ban, CheckCircle2, ChevronLeft, ChevronRight, CircleDashed, Clock, Loader2, Undo2, XCircle, AlertTriangle, type LucideIcon,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle, CardAction } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import type { Transformation } from '@/lib/api'

const TONES = {
  neutral: 'bg-slate-100 text-slate-700 ring-slate-300',
  info: 'bg-blue-50 text-blue-800 ring-blue-200',
  good: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  warn: 'bg-amber-50 text-amber-900 ring-amber-300',
  bad: 'bg-red-50 text-red-800 ring-red-200',
}
export type Tone = keyof typeof TONES

const STATUS: Record<string, [string, Tone, LucideIcon]> = {
  draft: ['Draft', 'neutral', CircleDashed],
  pending_approval: ['Awaiting approval', 'warn', Clock],
  pending: ['Awaiting approval', 'warn', Clock],
  approved: ['Approved', 'info', CheckCircle2],
  rejected: ['Rejected', 'bad', XCircle],
  superseded: ['Superseded', 'neutral', Ban],
  running: ['Running', 'info', Loader2],
  partial: ['Partially executed', 'warn', AlertTriangle],
  completed: ['Completed', 'good', CheckCircle2],
  failed: ['Failed', 'bad', XCircle],
  interrupted: ['Interrupted', 'warn', AlertTriangle],
  succeeded: ['Succeeded', 'good', CheckCircle2],
  rolled_back: ['Rolled back', 'neutral', Undo2],
  matched: ['Reconciled', 'good', CheckCircle2],
  mismatched: ['Mismatch', 'bad', XCircle],
}

export function Pill({ tone = 'neutral', icon: Icon, spin, children }: { tone?: Tone; icon?: LucideIcon; spin?: boolean; children: ReactNode }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ring-1 ring-inset', TONES[tone])}>
      {Icon && <Icon className={cn('size-3.5', spin && 'animate-spin')} aria-hidden />}
      {children}
    </span>
  )
}

export function StatusPill({ status }: { status: string }) {
  const [label, tone, icon] = STATUS[status] ?? [status, 'neutral', CircleDashed]
  return <Pill tone={tone} icon={icon} spin={status === 'running'}>{label}</Pill>
}

export function OriginPill({ origin, model }: { origin: string; model?: string | null }) {
  if (origin === 'openai') return <Pill tone="info">ChatGPT agent{model ? ` · ${model}` : ''}</Pill>
  if (origin === 'gemini') return <Pill tone="info">Gemini agent{model ? ` · ${model}` : ''}</Pill>
  if (origin === 'rules') return <Pill>Rule-based, not AI</Pill>
  return <Pill>Edited by a person</Pill>
}

export function PageHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-0.5 max-w-3xl text-sm text-muted-foreground">{description}</p>
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  )
}

export function Panel({ title, description, action, children, className }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string
}) {
  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
        {action && <CardAction>{action}</CardAction>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

export function Stats({ items }: { items: { label: string; value: number | string; hint?: string }[] }) {
  return (
    <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))]">
      {items.map((s) => (
        <div key={s.label} className="rounded-xl bg-card px-4 py-3 ring-1 ring-foreground/10">
          <div className="text-sm text-muted-foreground">{s.label}</div>
          <div className="mt-1 text-2xl font-semibold">{typeof s.value === 'number' ? s.value.toLocaleString() : s.value}</div>
          {s.hint && <div className="mt-0.5 text-xs text-muted-foreground">{s.hint}</div>}
        </div>
      ))}
    </div>
  )
}

export function Notice({ tone = 'info', children }: { tone?: Tone; children: ReactNode }) {
  return <div role="status" className={cn('mb-4 rounded-lg px-4 py-3 text-sm ring-1 ring-inset', TONES[tone])}>{children}</div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed px-4 py-8 text-center text-sm text-muted-foreground">{children}</div>
}

export function Picker({ value, onChange, options, label, disabled, className }: {
  value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; label: string; disabled?: boolean; className?: string
}) {
  return (
    <Select value={value} onValueChange={(v) => onChange(String(v))} items={options} disabled={disabled}>
      <SelectTrigger aria-label={label} className={cn('bg-card', className)}><SelectValue /></SelectTrigger>
      <SelectContent alignItemWithTrigger={false} className="w-auto max-w-sm">
        {options.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

export function Confirm({ open, onClose, title, description, confirmLabel, destructive, disabled, busy, onConfirm, children }: {
  open: boolean; onClose: () => void; title: string; description: string; confirmLabel: string
  destructive?: boolean; disabled?: boolean; busy: boolean; onConfirm: () => void; children?: ReactNode
}) {
  return (
    <AlertDialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        {children}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
          <Button variant={destructive ? 'destructive' : 'default'} disabled={disabled || busy} onClick={onConfirm}>
            {busy && <Loader2 className="animate-spin" />}{confirmLabel}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

export function usePager<T>(items: T[], size = 12) {
  const [page, setPage] = useState(0)
  const pages = Math.max(1, Math.ceil(items.length / size))
  const at = Math.min(page, pages - 1)
  const pager = items.length > size && (
    <div className="mt-3 flex items-center justify-end gap-2 text-sm text-muted-foreground">
      {at * size + 1}–{Math.min(items.length, (at + 1) * size)} of {items.length}
      <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={at === 0} onClick={() => setPage(at - 1)}><ChevronLeft /></Button>
      <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}><ChevronRight /></Button>
    </div>
  )
  return { rows: items.slice(at * size, (at + 1) * size), pager }
}

export function Value({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <span className="text-muted-foreground italic">null</span>
  if (v === '') return <span className="text-muted-foreground italic">empty</span>
  return <span className="font-mono text-[0.8rem] whitespace-pre-wrap">{String(v)}</span>
}

export const Hash = ({ value }: { value: string }) => <code title={value} className="font-mono text-xs">{value.slice(0, 12)}</code>
export const time = (iso: string | null) => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' }) : '–'
export const words = (code: string) => { const s = code.replaceAll('_', ' '); return s[0].toUpperCase() + s.slice(1) }

const LABELS: Record<string, string> = {
  direct_copy: 'Direct copy', string_to_integer: 'String to integer', integer_to_string: 'Integer to string',
  trim_whitespace: 'Trim', uppercase: 'Uppercase', lowercase: 'Lowercase',
}
export function describe(t: Transformation) {
  if (t.type === 'split_full_name') return `Split name: ${t.part}`
  if (t.type === 'default_value') return `Default: ${t.value}`
  if (t.type === 'date_format') return `${t.input_format} to ${t.output_format}`
  return LABELS[t.type] ?? t.type
}
export function Chain({ steps }: { steps: Transformation[] }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      {steps.map((t, i) => (
        <span key={i} className="flex items-center gap-1">
          {i > 0 && <ChevronRight className="size-3 text-muted-foreground" aria-hidden />}
          <span className="rounded bg-secondary px-1.5 py-0.5 text-xs whitespace-nowrap">{describe(t)}</span>
        </span>
      ))}
    </span>
  )
}
