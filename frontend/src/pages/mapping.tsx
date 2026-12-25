import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, Loader2, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { api, type AgentRun, type Issue, type Mapping, type MigrationDetail, type Planner as PlannerId, type PlanVersion, type Schemas, type Transformation } from '@/lib/api'
import { usePlanning } from '@/lib/planning'
import { useAction, useLoad, useStore } from '@/lib/store'
import { cn } from '@/lib/utils'
import { Confirm, Empty, Notice, OriginPill, PageHeader, Panel, Picker, Pill, StatusPill, describe, time } from '@/components/common'
import { WithMigration } from '@/components/gate'
import { IssueList, RiskList } from '@/components/plan'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const EDITABLE = ['draft', 'pending_approval', 'approved', 'rejected']

export default function MappingPage() {
  return (
    <>
      <PageHeader title="Mapping workbench" description="Generate a plan, then adjust how each target field is filled. Saving creates a new version that needs approval." />
      <WithMigration>{(m) => (
        <>
          <Planner m={m} />
          {m.plan && <Editor key={m.plan.id} m={m} plan={m.plan} />}
          <Trace id={m.id} />
        </>
      )}</WithMigration>
    </>
  )
}

function Planner({ m }: { m: MigrationDetail }) {
  const { config } = useStore()
  const { job, start } = usePlanning()
  const running = job?.status === 'running' ? job : null
  const busy = !!running
  const [choice, setChoice] = useState<PlannerId | null>(null)
  const [confirm, setConfirm] = useState(false)
  const planner = choice ?? (config?.openai_configured ? 'openai' : config?.gemini_configured ? 'gemini' : 'rules')
  const ai = planner === 'openai' ? { name: 'ChatGPT', company: 'OpenAI', key: 'OPENAI_API_KEY', ready: config?.openai_configured }
    : planner === 'gemini' ? { name: 'Gemini', company: 'Google', key: 'GEMINI_API_KEY', ready: config?.gemini_configured } : null
  const locked = !EDITABLE.includes(m.status)
  const propose = () => {
    setConfirm(false)
    start(m, planner)
  }
  return (
    <Panel className="mb-5" title={m.plan ? 'Generate a new proposal' : 'Generate a mapping plan'}
      description={`Source: ${m.source_name}, ${m.source_count} records. The planner inspects both schemas, samples and profiles the source, validates its mappings, then submits a plan. It cannot write data.`}>
      {locked ? <p className="text-muted-foreground">The plan is locked because execution has started. To use a different plan, roll back and create a new migration.</p> : (
        <div className="flex flex-wrap items-center gap-3">
          <Picker label="Planner" className="w-72" value={planner} disabled={busy} onChange={(v) => setChoice(v as PlannerId)} options={[
            { value: 'openai', label: `ChatGPT agent (${config?.openai_model ?? ''})` },
            { value: 'gemini', label: `Gemini agent (${config?.gemini_model ?? ''})` }, { value: 'rules', label: 'Rule-based planner (not AI)' }]} />
          <Button disabled={busy || (!!ai && !ai.ready)} onClick={() => m.plan ? setConfirm(true) : propose()}>
            {busy ? <Loader2 className="animate-spin" /> : <Sparkles />}{busy ? 'Planning…' : 'Generate plan'}
          </Button>
          {ai && !ai.ready &&
            <span className="text-muted-foreground">Set {ai.key} in backend/.env and restart the server to use {ai.name}.</span>}
          {running && <span className="text-muted-foreground">{running.migrationId === m.id ? 'Progress is in the pop-up. You can use other pages meanwhile.' : `A plan for #${running.migrationId} ${running.migrationName} is being generated. Only one can run at a time.`}</span>}
          {ai?.ready && !busy && <span className="text-muted-foreground">Sends sample records to {ai.company}. Use the rule-based planner for confidential data.</span>}
          {planner === 'rules' && !busy && <span className="text-muted-foreground">Uses field names and data profiling. It does not read your answers to questions.</span>}
        </div>
      )}
      <Confirm open={confirm} onClose={() => setConfirm(false)} busy={busy} onConfirm={propose} confirmLabel="Generate new version"
        title="Replace the current proposal?" description={`Version ${m.plan?.version} stays in the history. The new version will need its own approval.`} />
    </Panel>
  )
}

const FRESH: Record<string, Transformation> = {
  split_full_name: { type: 'split_full_name', part: 'first' },
  default_value: { type: 'default_value', value: '' },
  date_format: { type: 'date_format', input_format: 'MM/DD/YYYY', output_format: 'YYYY-MM-DD' },
}

function Editor({ m, plan }: { m: MigrationDetail; plan: PlanVersion }) {
  const { schemas, actor } = useStore()
  const { busy, run } = useAction()
  const { job } = usePlanning()
  const planning = job?.status === 'running' && job.migrationId === m.id
  const [draft, setDraft] = useState<Mapping[]>(plan.content.mappings)
  const [note, setNote] = useState('')
  const [issues, setIssues] = useState<Issue[]>(plan.issues ?? [])
  const [checkError, setCheckError] = useState<string | null>(null)
  const locked = !EDITABLE.includes(m.status)
  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(plan.content.mappings), [draft, plan])

  useEffect(() => {
    let active = true
    const timer = setTimeout(() => {
      api<{ issues: Issue[] }>(`/migrations/${m.id}/validate`, { mappings: draft }).then(
        (r) => { if (active) { setIssues(r.issues); setCheckError(null) } },
        (e: Error) => { if (active) setCheckError(e.message) })
    }, 250)
    return () => { active = false; clearTimeout(timer) }
  }, [draft, m.id])

  if (!schemas) return null
  const change = (target: string, patch: Partial<Mapping> | null) => setDraft((all) => patch === null
    ? all.filter((x) => x.target_field !== target)
    : all.map((x) => x.target_field === target ? { ...x, confidence: null, rationale: 'Edited by a person.', ...patch } : x))
  const add = (target: string) => setDraft((all) => [...all,
    { target_field: target, source_field: m.source_fields[0].name, transformations: [{ type: 'direct_copy' }], confidence: null, rationale: 'Added by a person.' }])
  const errors = issues.filter((i) => i.level === 'error')
  const save = () => run(() => api(`/migrations/${m.id}/versions`, { actor, base_version: plan.version, mappings: draft, change_note: note }), `Version ${plan.version + 1} saved. It needs approval.`)

  return (
    <>
      <Panel className="mb-5" title={`Plan version ${plan.version}`} description={plan.content.summary}
        action={<span className="flex flex-wrap justify-end gap-2"><OriginPill origin={plan.origin} model={plan.model} /><StatusPill status={plan.status} /></span>}>
        {planning && dirty && <Notice tone="warn">A new plan is being generated and will replace unsaved changes. If you save first, your version is kept and the new plan is discarded.</Notice>}
        <div className="mb-2 hidden grid-cols-[13rem_1.5rem_1fr_1.5rem_13rem_2rem] gap-3 border-b pb-2 font-medium lg:grid">
          <span>Source field</span><span /><span>Transformations, in order</span><span /><span>Target field</span><span />
        </div>
        <div className="divide-y">
          {schemas.target.fields.map((f) => {
            const mapping = draft.find((x) => x.target_field === f.name)
            const problem = errors.find((i) => i.target_field === f.name)
            return (
              <div key={f.name} data-target={f.name} className={cn('grid items-start gap-3 py-3 lg:grid-cols-[13rem_1.5rem_1fr_1.5rem_13rem_2rem]', problem && 'bg-red-50/60')}>
                {mapping ? (
                  <Picker label={`Source for ${f.name}`} disabled={locked} className="w-full" value={mapping.source_field ?? ''} onChange={(v) => change(f.name, { source_field: v || null })}
                    options={[{ value: '', label: 'No source (constant)' }, ...m.source_fields.map((s) => ({ value: s.name, label: `${s.name} (${s.type})` }))]} />
                ) : <Button variant="outline" disabled={locked} onClick={() => add(f.name)}><Plus />Map this field</Button>}
                <ArrowRight className="mt-2 hidden size-4 text-muted-foreground lg:block" aria-hidden />
                <div>
                  {mapping ? <ChainEditor schemas={schemas} chain={mapping.transformations} integer={f.type === 'integer'} label={f.name} disabled={locked} onChange={(transformations) => change(f.name, { transformations })} />
                    : <p className="pt-1.5 text-muted-foreground">Not mapped. The field will be empty.</p>}
                  {problem && <p className="mt-1.5 font-medium text-red-800">{problem.message}</p>}
                  {mapping?.rationale && <p className="mt-1.5 text-xs text-muted-foreground">{mapping.rationale}{mapping.confidence !== null && ` Confidence ${Math.round(mapping.confidence * 100)}%.`}</p>}
                </div>
                <ArrowRight className="mt-2 hidden size-4 text-muted-foreground lg:block" aria-hidden />
                <div className="pt-1"><code className="font-mono text-xs font-medium">{f.name}</code><div className="text-xs text-muted-foreground">{f.type}{f.required ? ', required' : ', optional'}</div></div>
                {mapping ? <Button variant="ghost" size="icon" disabled={locked} aria-label={`Remove mapping for ${f.name}`} onClick={() => change(f.name, null)}><Trash2 /></Button> : <span />}
              </div>
            )
          })}
        </div>
        {!locked && (
          <div className="mt-4 flex flex-wrap items-center gap-3 border-t pt-4">
            <Input aria-label="Change note" className="max-w-sm" placeholder="What changed and why (optional)" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
            <Button disabled={!dirty || busy || !!checkError} onClick={() => void save()}>Save as version {plan.version + 1}</Button>
            <Button variant="outline" disabled={!dirty || busy} onClick={() => setDraft(plan.content.mappings)}>Discard changes</Button>
            {checkError ? <span className="text-red-800">{checkError}</span>
              : dirty && plan.status === 'approved' && <span className="text-muted-foreground">Version {plan.version} is approved. Saving requires a new approval.</span>}
          </div>
        )}
      </Panel>
      <div className="mb-5 grid gap-5 lg:grid-cols-2">
        <Panel title="Risks" description={plan.origin === 'user' ? 'Carried over from the last generated proposal.' : 'Reported by the planner for this proposal.'}><RiskList risks={plan.content.risks} /></Panel>
        <Panel title="Clarification questions" description="Answers are recorded in the audit history and given to the AI planner on the next proposal."><Questions m={m} plan={plan} /></Panel>
      </div>
      <Panel className="mb-5" title="Schema checks" description="Computed from the mappings above, including unsaved changes."><IssueList issues={issues} />{!issues.length && <Empty>No problems found.</Empty>}</Panel>
    </>
  )
}

function ChainEditor({ schemas, chain, integer, label, disabled, onChange }: {
  schemas: Schemas; chain: Transformation[]; integer: boolean; label: string; disabled: boolean; onChange: (c: Transformation[]) => void
}) {
  const formats = ((schemas.transformations.find((t) => t.type === 'date_format')?.params.input_format ?? []) as string[]).map((f) => ({ value: f, label: f }))
  const set = (i: number, t: Transformation) => onChange(chain.map((x, n) => n === i ? t : x))
  return (
    <div className="flex flex-wrap items-center gap-2">
      {chain.map((t, i) => (
        <span key={i} className={cn('flex min-h-8 items-center gap-1.5 rounded-lg bg-secondary pr-1 pl-2.5', (disabled || chain.length === 1) && !t.part && !('value' in t) && !t.input_format && 'pr-2.5')}>
          {t.type === 'split_full_name' ? <>Split name
            <Picker label={`Name part for ${label}`} disabled={disabled} value={t.part!} onChange={(v) => set(i, { ...t, part: v as 'first' | 'last' })} options={[{ value: 'first', label: 'First' }, { value: 'last', label: 'Last' }]} /></>
            : t.type === 'default_value' ? <>Default
              <Input aria-label={`Default value for ${label}`} disabled={disabled} className="w-28 bg-card" value={String(t.value)}
                onChange={(e) => { const v = e.target.value; set(i, { ...t, value: integer && /^-?\d{1,15}$/.test(v) ? Number(v) : v }) }} /></>
              : t.type === 'date_format' ? <>
                <Picker label={`Input date format for ${label}`} disabled={disabled} value={t.input_format!} onChange={(v) => set(i, { ...t, input_format: v })} options={formats} />to
                <Picker label={`Output date format for ${label}`} disabled={disabled} value={t.output_format!} onChange={(v) => set(i, { ...t, output_format: v })} options={formats} /></>
                : describe(t)}
          {!disabled && chain.length > 1 && <Button variant="ghost" size="icon-xs" aria-label={`Remove ${describe(t)} from ${label}`} onClick={() => onChange(chain.filter((_, n) => n !== i))}><X /></Button>}
        </span>
      ))}
      {!disabled && chain.length < 8 && (
        <Picker label={`Add a transformation to ${label}`} value="" onChange={(type) => type && onChange([...(chain.length === 1 && chain[0].type === 'direct_copy' ? [] : chain), FRESH[type] ?? { type }])}
          options={[{ value: '', label: 'Add step' }, ...schemas.transformations.map((t) => ({ value: t.type, label: t.label }))]} />
      )}
    </div>
  )
}

function Questions({ m, plan }: { m: MigrationDetail; plan: PlanVersion }) {
  const { actor } = useStore()
  const { busy, run } = useAction()
  const [text, setText] = useState<Record<string, string>>({})
  const questions = plan.content.clarification_questions
  if (!questions.length) return <Empty>The planner had no questions.</Empty>
  return (
    <ul className="divide-y">
      {questions.map((q) => {
        const saved = m.answers.find((a) => a.question === q.question)
        const value = text[q.question] ?? saved?.answer ?? ''
        return (
          <li key={q.question} className="py-3 first:pt-0 last:pb-0">
            <p>{q.question}</p>
            <form className="mt-1.5 flex gap-2" onSubmit={(e) => { e.preventDefault(); void run(() => api(`/migrations/${m.id}/answers`, { question: q.question, answer: value, actor }), 'Answer saved') }}>
              <Input aria-label={`Answer: ${q.question}`} value={value} maxLength={1000} placeholder="Your answer" onChange={(e) => setText({ ...text, [q.question]: e.target.value })} />
              <Button type="submit" variant="outline" disabled={busy || !value.trim() || value === saved?.answer}>Save</Button>
            </form>
            {saved && <p className="mt-1 text-xs text-muted-foreground">Answered by {saved.answered_by}, {time(saved.answered_at)}</p>}
          </li>
        )
      })}
    </ul>
  )
}

function Trace({ id }: { id: number }) {
  const { data } = useLoad<AgentRun[]>(`/migrations/${id}/agent-runs`)
  if (!data?.length) return null
  return (
    <Panel title="Planner activity" description="Every tool call the planner made, with its arguments and result.">
      {data.map((r) => (
        <details key={r.id} className="border-b py-2 last:border-0">
          <summary className="cursor-pointer">
            <span className="ml-1 inline-flex flex-wrap items-center gap-2 align-middle">
              <OriginPill origin={r.planner} model={r.model} /><StatusPill status={r.status} />{r.plan_version && `Version ${r.plan_version}`}
              <span className="text-muted-foreground">{r.steps.length} tool calls, {time(r.started_at)}</span>
            </span>
          </summary>
          {r.error && <Notice tone="bad">{r.error}</Notice>}
          <ol className="mt-2 space-y-1 pl-4">
            {r.steps.map((s, i) => (
              <li key={i}>
                <details>
                  <summary className="cursor-pointer"><code className="font-mono text-xs">{i + 1}. {s.tool}</code> {!s.ok && <Pill tone="bad">Refused</Pill>}</summary>
                  <pre className="my-1 max-h-72 overflow-auto rounded-lg bg-muted p-3 text-xs">{JSON.stringify({ arguments: s.args, result: s.result }, null, 2)}</pre>
                </details>
              </li>
            ))}
          </ol>
        </details>
      ))}
    </Panel>
  )
}
