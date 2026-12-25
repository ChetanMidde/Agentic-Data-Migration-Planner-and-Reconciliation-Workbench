import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play, RotateCcw } from 'lucide-react'
import { api, type DryRun, type MigrationDetail, type PlanVersion, type Run } from '@/lib/api'
import { useAction, useLoad, useStore } from '@/lib/store'
import { Confirm, Empty, Notice, PageHeader, Panel, Picker, Stats } from '@/components/common'
import { WithPlan } from '@/components/gate'
import { RunsTable } from '@/components/runs'
import { Button } from '@/components/ui/button'

export default function Execution() {
  return (
    <>
      <PageHeader title="Migration execution" description="Writes valid records to the target in batches and quarantines the rest. Each batch commits completely or not at all." />
      <WithPlan>{(m, plan) => <Body m={m} plan={plan} />}</WithPlan>
    </>
  )
}

function Body({ m, plan }: { m: MigrationDetail; plan: PlanVersion }) {
  const { actor, config, refresh } = useStore()
  const { busy, run } = useAction()
  const { data: runs, error } = useLoad<Run[]>(`/migrations/${m.id}/runs`)
  const { data: dry } = useLoad<DryRun | null>(`/migrations/${m.id}/dry-run`)
  const [open, setOpen] = useState(false)
  const [failAfter, setFailAfter] = useState('')
  const running = busy || m.status === 'running'
  useEffect(() => {
    if (!running) return
    const timer = setInterval(refresh, 700)
    return () => clearInterval(timer)
  }, [running, refresh])

  const retry = m.attempts > 0
  const allowed = ['approved', 'partial', 'completed'].includes(m.status)
  const tested = dry?.summary.plan_version === plan.version
  const size = config?.batch_size ?? 50
  const latest = runs?.[0]
  const start = async () => {
    await run(async () => {
      const r = await api<Run>(`/migrations/${m.id}/execute`, { actor, version: plan.version, simulate_failure_after_batches: failAfter === '' ? null : Number(failAfter) })
      if (r.status !== 'completed') throw new Error(`${r.error}. ${r.inserted} records were kept. Retry to finish.`)
    }, 'Execution completed')
    setOpen(false)
    setFailAfter('')
  }
  return (
    <>
      <Stats items={[
        { label: 'Source records', value: m.source_count }, { label: 'In the target from this migration', value: m.inserted },
        { label: 'Rejected', value: m.quarantined - m.duplicates }, { label: 'Duplicates', value: m.duplicates }, { label: 'Attempts', value: m.attempts }]} />
      {m.status === 'partial' && <Notice tone="warn">The last attempt stopped early. Committed records were kept. Retrying skips them and processes the rest.</Notice>}
      {allowed && !retry && !tested && <Notice tone="warn">Version {plan.version} has not had a dry run. <Link className="font-medium underline" to="/dry-run">Run one first</Link> to see what will be rejected.</Notice>}
      <Panel className="mb-5" title={retry ? 'Retry' : 'Execute'} description={`Plan version ${plan.version}, in batches of ${size}.`}>
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!allowed || running} onClick={() => setOpen(true)}>{retry ? <RotateCcw /> : <Play />}{running ? 'Running…' : retry ? 'Retry execution' : 'Execute migration'}</Button>
          {!allowed && m.status !== 'running' && <span className="text-muted-foreground">{m.status === 'rolled_back' ? 'This migration was rolled back and is closed. Create a new migration to run again.' : `Version ${plan.version} must be approved first.`}</span>}
          {allowed && m.status === 'completed' && <span className="text-muted-foreground">All records are processed. A retry inserts only records that were rejected before and are valid now.</span>}
        </div>
        {latest && running && <div className="mt-4"><progress className="h-2 w-full accent-primary" max={m.source_count} value={latest.total} aria-label="Records processed" /></div>}
      </Panel>
      <Panel title="Attempts">{error ? <Notice tone="bad">{error}</Notice> : runs?.length ? <RunsTable runs={runs} /> : <Empty>This migration has not been executed.</Empty>}</Panel>
      <Confirm open={open} onClose={() => setOpen(false)} busy={busy} onConfirm={() => void start()} confirmLabel={retry ? 'Retry' : 'Execute'}
        title={retry ? `Retry ${m.name}?` : `Execute ${m.name}?`}
        description={tested && !retry ? `The dry run expects ${dry!.summary.accepted} inserts and ${dry!.summary.rejected} rejected records. You can roll back afterwards.` : 'Valid records will be written to the target. You can roll back afterwards.'}>
        <div className="grid gap-1.5 text-sm">
          <span className="font-medium">Failure test</span>
          <Picker label="Failure test" className="w-full" value={failAfter} onChange={setFailAfter} options={[
            { value: '', label: 'Off, run normally' }, ...[1, 2, 4].map((n) => ({ value: String(n), label: `Stop with an error after ${n * size} records` }))]} />
          <span className="text-xs text-muted-foreground">Stops the run partway so you can test recovery.</span>
        </div>
      </Confirm>
    </>
  )
}
