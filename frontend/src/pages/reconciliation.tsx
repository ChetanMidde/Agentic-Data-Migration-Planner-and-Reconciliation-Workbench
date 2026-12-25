import { Scale } from 'lucide-react'
import { api, type MigrationDetail, type Reconciliation } from '@/lib/api'
import { useAction, useLoad, useStore } from '@/lib/store'
import { ExpectedActualBars } from '@/components/charts'
import { Empty, Hash, Notice, PageHeader, Panel, Pill, Stats, Value, time, usePager } from '@/components/common'
import { WithPlan } from '@/components/gate'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

export default function ReconciliationPage() {
  return (
    <>
      <PageHeader title="Reconciliation" description="Recomputes what the approved plan should produce, then compares it with the rows actually in the target." />
      <WithPlan>{(m) => <Body m={m} />}</WithPlan>
    </>
  )
}

function Body({ m }: { m: MigrationDetail }) {
  const { actor } = useStore()
  const { busy, run } = useAction()
  const { data, error } = useLoad<Reconciliation | null>(`/migrations/${m.id}/reconciliation`)
  const allowed = m.status === 'completed' || m.status === 'partial'
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Button disabled={!allowed || busy} onClick={() => void run(() => api(`/migrations/${m.id}/reconcile`, { actor }), 'Reconciliation finished')}><Scale />Run reconciliation</Button>
        {!allowed && <span className="text-sm text-muted-foreground">{m.status === 'rolled_back' ? 'This migration was rolled back.' : 'Execute the migration first.'}</span>}
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      {data ? <Report data={data} m={m} /> : <Empty>No reconciliation has been run.</Empty>}
    </>
  )
}

function Report({ data, m }: { data: Reconciliation; m: MigrationDetail }) {
  const r = data.report
  const lost = [...r.missing.map((x) => ({ ...x, kind: 'Missing' })), ...r.unexpected.map((x) => ({ ...x, kind: 'Unexpected' }))]
  const failed = r.checks.filter((c) => !c.passed)
  const { rows, pager } = usePager(lost)
  const dup = r.checks.find((c) => c.name === 'Duplicates match')
  return (
    <>
      {m.status === 'rolled_back' ? <Notice tone="neutral">This report was made before the rollback, {time(data.created_at)}.</Notice>
        : r.attempt !== m.attempts && <Notice tone="warn">This report covers attempt {r.attempt}, but there have been {m.attempts} attempts. Run it again.</Notice>}
      <Notice tone={data.status === 'matched' ? 'good' : 'bad'}>
        <span className="font-medium">{data.status === 'matched' ? 'The target matches the approved plan.' : 'The target does not match the approved plan.'}</span> Checked {time(data.created_at)}.
        {failed.length > 0 && <ul className="mt-1 list-disc pl-5">{failed.map((c) => <li key={c.name}>{c.explanation}</li>)}</ul>}
      </Notice>
      <Stats items={[
        { label: 'Source', value: r.source_count }, { label: 'Accepted by plan', value: r.accepted }, { label: 'Rejected by plan', value: r.rejected },
        { label: 'In target', value: r.inserted }, { label: 'Duplicates', value: r.duplicates }, { label: 'Missing', value: r.missing.length }, { label: 'Identical records', value: r.matched_records }]} />
      <div className="mb-5 grid gap-5 xl:grid-cols-[3fr_2fr]">
        <Panel title="Checks">
          <Table>
            <TableHeader><TableRow><TableHead>Check</TableHead><TableHead className="text-right">Expected</TableHead><TableHead className="text-right">Actual</TableHead><TableHead>Result</TableHead></TableRow></TableHeader>
            <TableBody>{r.checks.map((c) => (
              <TableRow key={c.name}><TableCell className="whitespace-normal">{c.name}</TableCell><TableCell className="text-right tabular-nums">{c.expected}</TableCell><TableCell className="text-right tabular-nums">{c.actual}</TableCell>
                <TableCell><Pill tone={c.passed ? 'good' : 'bad'}>{c.passed ? 'Pass' : 'Fail'}</Pill></TableCell></TableRow>))}</TableBody>
          </Table>
        </Panel>
        <Panel title="Expected and actual counts">
          <ExpectedActualBars data={[{ label: 'Accepted', Expected: r.accepted, Actual: r.inserted }, { label: 'Rejected', Expected: r.rejected, Actual: r.quarantined }, { label: 'Duplicates', Expected: dup?.expected ?? 0, Actual: r.duplicates }]} />
        </Panel>
      </div>
      <Panel title="Changed records" className="mb-5" description="Target rows whose values differ from what the plan produces.">
        {!r.mismatched.length ? <Empty>No target rows were changed.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Record</TableHead><TableHead>Customer</TableHead><TableHead>Field</TableHead><TableHead>Expected</TableHead><TableHead>Actual</TableHead><TableHead>Expected hash</TableHead><TableHead>Actual hash</TableHead></TableRow></TableHeader>
            <TableBody>{r.mismatched.flatMap((x) => x.fields.map((f) => (
              <TableRow key={x.source_record_id + f.field}><TableCell className="font-mono text-xs">{x.source_record_id}</TableCell><TableCell>{x.customer_id}</TableCell><TableCell className="font-mono text-xs">{f.field}</TableCell>
                <TableCell><Value v={f.expected} /></TableCell><TableCell><Value v={f.actual} /></TableCell><TableCell><Hash value={x.expected_hash} /></TableCell><TableCell><Hash value={x.actual_hash} /></TableCell></TableRow>)))}</TableBody>
          </Table>)}
      </Panel>
      <Panel title="Missing and unexpected records">
        {!lost.length ? <Empty>Every accepted record is in the target, and nothing extra is.</Empty> : <>
          <Table>
            <TableHeader><TableRow><TableHead>Record</TableHead><TableHead>Customer</TableHead><TableHead>Problem</TableHead><TableHead>Explanation</TableHead></TableRow></TableHeader>
            <TableBody>{rows.map((x) => <TableRow key={x.source_record_id}><TableCell className="font-mono text-xs">{x.source_record_id}</TableCell><TableCell>{x.customer_id}</TableCell><TableCell><Pill tone="bad">{x.kind}</Pill></TableCell><TableCell className="whitespace-normal">{x.reason}</TableCell></TableRow>)}</TableBody>
          </Table>{pager}</>}
      </Panel>
    </>
  )
}
