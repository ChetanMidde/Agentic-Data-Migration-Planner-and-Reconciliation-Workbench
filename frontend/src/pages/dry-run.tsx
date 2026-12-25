import { FlaskConical } from 'lucide-react'
import { api, type DryRun, type MigrationDetail, type PlanVersion } from '@/lib/api'
import { useAction, useLoad, useStore } from '@/lib/store'
import { CountBars } from '@/components/charts'
import { Empty, Hash, Notice, PageHeader, Panel, Stats, Value, time, usePager, words } from '@/components/common'
import { WithPlan } from '@/components/gate'
import { RejectedTable } from '@/components/records'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

export default function DryRunPage() {
  return (
    <>
      <PageHeader title="Dry run" description="Runs the approved plan over every source record and validates the result, without writing to the target." />
      <WithPlan>{(m, plan) => <Body m={m} plan={plan} />}</WithPlan>
    </>
  )
}

function Body({ m, plan }: { m: MigrationDetail; plan: PlanVersion }) {
  const { actor } = useStore()
  const { busy, run } = useAction()
  const { data, error } = useLoad<DryRun | null>(`/migrations/${m.id}/dry-run`)
  const allowed = m.status === 'approved'
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Button disabled={!allowed || busy} onClick={() => void run(() => api(`/migrations/${m.id}/dry-run`, { actor, version: plan.version }), 'Dry run finished')}><FlaskConical />Run dry run for version {plan.version}</Button>
        {!allowed && <span className="text-sm text-muted-foreground">{['draft', 'pending_approval', 'rejected'].includes(m.status) ? `Version ${plan.version} must be approved first.` : 'Dry runs are only available before execution.'}</span>}
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      {!data ? <Empty>No dry run yet.</Empty> : <Result data={data} current={plan.version} />}
    </>
  )
}

function Result({ data, current }: { data: DryRun; current: number }) {
  const s = data.summary
  const rejected = data.records.filter((r) => !r.accepted)
  const accepted = data.records.filter((r) => r.accepted)
  const { rows, pager } = usePager(accepted)
  const bars = (counts: Record<string, number>, label: (k: string) => string) => Object.entries(counts).map(([k, count]) => ({ label: label(k), count }))
  return (
    <>
      {s.plan_version !== current && <Notice tone="warn">These results are for version {s.plan_version}. The current plan is version {current}.</Notice>}
      <Stats items={[
        { label: 'Source records', value: s.source_count }, { label: 'Accepted', value: s.accepted },
        { label: 'Rejected', value: s.rejected, hint: `Includes ${s.duplicates} duplicates` }, { label: 'Missing values', value: s.errors_by_code.missing_required ?? 0 },
        { label: 'Invalid types', value: s.errors_by_code.invalid_type ?? 0 }]} />
      <Notice tone={s.target_unchanged ? 'good' : 'bad'}>
        {s.target_unchanged ? 'The target was not changed.' : 'The target changed during this dry run.'} Checksum before <Hash value={s.target_checksum_before} />, after <Hash value={s.target_checksum_after} />. Finished {time(data.created_at)}.
      </Notice>
      {rejected.length > 0 && (
        <div className="mb-5 grid gap-5 lg:grid-cols-2">
          <Panel title="Errors by type"><CountBars data={bars(s.errors_by_code, words)} name="Errors" /></Panel>
          <Panel title="Errors by target field"><CountBars data={bars(s.errors_by_field, (k) => k)} name="Errors" /></Panel>
        </div>
      )}
      <Panel title="Records">
        <Tabs defaultValue="rejected">
          <TabsList><TabsTrigger value="rejected">Rejected ({rejected.length})</TabsTrigger><TabsTrigger value="accepted">Accepted ({accepted.length})</TabsTrigger></TabsList>
          <TabsContent value="rejected"><RejectedTable records={rejected} empty="No records were rejected." /></TabsContent>
          <TabsContent value="accepted">
            {!accepted.length ? <Empty>No records were accepted.</Empty> : <>
              <Table>
                <TableHeader><TableRow><TableHead>Record</TableHead>{Object.keys(accepted[0].target).map((k) => <TableHead key={k} className="font-mono text-xs">{k}</TableHead>)}</TableRow></TableHeader>
                <TableBody>{rows.map((r) => <TableRow key={r.source_record_id}><TableCell className="font-mono text-xs">{r.source_record_id}</TableCell>{Object.entries(r.target).map(([k, v]) => <TableCell key={k}><Value v={v} /></TableCell>)}</TableRow>)}</TableBody>
              </Table>{pager}</>}
          </TabsContent>
        </Tabs>
      </Panel>
    </>
  )
}
