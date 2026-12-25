import type { Run } from '@/lib/api'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { StatusPill, time } from './common'

export function RunsTable({ runs }: { runs: Run[] }) {
  const num = 'text-right tabular-nums'
  return (
    <Table>
      <TableHeader><TableRow>
        {runs[0]?.migration_name && <TableHead>Migration</TableHead>}<TableHead>Attempt</TableHead><TableHead>Status</TableHead><TableHead>Plan</TableHead><TableHead className={num}>Processed</TableHead><TableHead className={num}>Inserted</TableHead>
        <TableHead className={num}>Quarantined</TableHead><TableHead className={num}>Already done</TableHead><TableHead className={num}>Batches</TableHead><TableHead>Started</TableHead><TableHead>Finished</TableHead><TableHead>By</TableHead></TableRow></TableHeader>
      <TableBody>
        {runs.map((r) => (
          <TableRow key={r.id}>
            {r.migration_name && <TableCell>#{r.migration_id} {r.migration_name}</TableCell>}
            <TableCell>{r.attempt === 1 ? '1' : `${r.attempt} (retry)`}</TableCell>
            <TableCell><StatusPill status={r.status} />{r.error && <div className="mt-1 max-w-72 text-xs whitespace-normal text-muted-foreground">{r.error}</div>}</TableCell>
            <TableCell>v{r.plan_version}</TableCell>
            <TableCell className={num}>{r.total}</TableCell><TableCell className={num}>{r.inserted}</TableCell><TableCell className={num}>{r.quarantined}</TableCell>
            <TableCell className={num}>{r.skipped}</TableCell><TableCell className={num}>{r.batches_committed}</TableCell>
            <TableCell>{time(r.started_at)}</TableCell><TableCell>{time(r.finished_at)}</TableCell><TableCell>{r.triggered_by}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
