import { useNavigate } from 'react-router-dom'
import type { DashboardData, Migration } from '@/lib/api'
import { useLoad, useStore } from '@/lib/store'
import { CountBars, OutcomeBars } from '@/components/charts'
import { Empty, Notice, PageHeader, Panel, StatusPill, Stats, time, words } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

const NEXT: Record<Migration['status'], [string, string]> = {
  draft: ['/mapping', 'Generate plan'], pending_approval: ['/approvals', 'Review plan'], rejected: ['/mapping', 'Revise plan'],
  approved: ['/dry-run', 'Dry run'], running: ['/execution', 'View run'], partial: ['/execution', 'Resume'],
  completed: ['/reconciliation', 'Reconcile'], rolled_back: ['/history', 'View history'],
}

export default function Dashboard() {
  const { select, schemas } = useStore()
  const navigate = useNavigate()
  const { data, error } = useLoad<DashboardData>('/dashboard')
  if (error) return <Notice tone="bad">{error}</Notice>
  if (!data) return null
  const executed = data.migrations.filter((m) => m.attempts > 0 && m.status !== 'rolled_back').slice(0, 6)
  const errors = Object.entries(data.errors_by_code).map(([k, count]) => ({ label: words(k), count }))
  return (
    <>
      <PageHeader title="Dashboard" description="Migrations into the customers table, and what needs attention." />
      <Stats items={[
        { label: 'Source records', value: data.source_records, hint: schemas?.source.name },
        { label: 'Target records', value: data.target_records },
        { label: 'Plans awaiting approval', value: data.awaiting_approval },
        { label: 'Records in quarantine', value: data.open_quarantine, hint: 'Excludes rolled-back migrations' },
      ]} />
      <Panel title="Migrations" className="mb-5">
        {data.migrations.length === 0 ? <Empty>No migrations yet. Use “New migration” to create the first one.</Empty> : (
          <Table>
            <TableHeader><TableRow>
              <TableHead>Migration</TableHead><TableHead>Status</TableHead><TableHead className="text-right">Plan</TableHead><TableHead className="text-right">Inserted</TableHead>
              <TableHead className="text-right">Rejected</TableHead><TableHead className="text-right">Duplicates</TableHead><TableHead className="text-right">Attempts</TableHead>
              <TableHead>Reconciliation</TableHead><TableHead /></TableRow></TableHeader>
            <TableBody>
              {data.migrations.map((m) => (
                <TableRow key={m.id}>
                  <TableCell className="font-medium">#{m.id} {m.name}<div className="text-xs font-normal text-muted-foreground">from {m.source_name}</div></TableCell>
                  <TableCell><StatusPill status={m.status} /></TableCell>
                  <TableCell className="text-right">{m.current_version ? `v${m.current_version}` : '–'}</TableCell>
                  <TableCell className="text-right tabular-nums">{m.inserted}</TableCell>
                  <TableCell className="text-right tabular-nums">{m.quarantined - m.duplicates}</TableCell>
                  <TableCell className="text-right tabular-nums">{m.duplicates}</TableCell>
                  <TableCell className="text-right tabular-nums">{m.attempts}</TableCell>
                  <TableCell>{m.reconciliation ? <StatusPill status={m.reconciliation} /> : <span className="text-muted-foreground">Not run</span>}</TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant="outline" onClick={() => { select(m.id); navigate(NEXT[m.status][0]) }}>{NEXT[m.status][1]}</Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Panel>
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Record outcomes by migration" description="Records processed so far. The table above has the exact counts.">
          {executed.length ? <OutcomeBars data={executed.map((m) => ({ label: `#${m.id} ${m.name}`.slice(0, 20), Inserted: m.inserted, Rejected: m.quarantined - m.duplicates, Duplicates: m.duplicates }))} />
            : <Empty>Shown after a migration has executed.</Empty>}
        </Panel>
        <Panel title="Quarantine errors by type" description="Field errors across all active migrations.">
          {errors.length ? <CountBars data={errors} name="Errors" /> : <Empty>No records are in quarantine.</Empty>}
        </Panel>
        <Panel title="Recent activity" className="lg:col-span-2">
          {data.recent_events.length === 0 ? <Empty>Nothing has happened yet.</Empty> : (
            <ul className="divide-y">
              {data.recent_events.map((e) => (
                <li key={e.id} className="flex flex-wrap justify-between gap-x-4 py-2 first:pt-0 last:pb-0">
                  <span><span className="font-medium">{words(e.event_type)}</span> <span className="text-muted-foreground">{e.migration_name} · {e.actor}</span></span>
                  <time className="text-muted-foreground">{time(e.created_at)}</time>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </>
  )
}
