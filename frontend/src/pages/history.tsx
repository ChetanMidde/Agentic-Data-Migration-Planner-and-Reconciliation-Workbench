import { useState } from 'react'
import { Undo2 } from 'lucide-react'
import { api, type HistoryData, type MigrationDetail } from '@/lib/api'
import { useAction, useLoad, useStore } from '@/lib/store'
import { Confirm, Empty, Hash, Notice, PageHeader, Panel, Picker, Pill, StatusPill, time, usePager, words } from '@/components/common'
import { RunsTable } from '@/components/runs'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

export default function HistoryPage() {
  const { selected } = useStore()
  const [scope, setScope] = useState('selected')
  const { data, error } = useLoad<HistoryData>(scope === 'all' || !selected ? '/history' : `/history?migration_id=${selected.id}`)
  return (
    <>
      <PageHeader title="Audit and rollback" description="Every decision, execution, retry and rollback, with who did it and when.">
        <Picker label="Scope" value={scope} onChange={setScope} options={[{ value: 'selected', label: 'Selected migration' }, { value: 'all', label: 'All migrations' }]} />
      </PageHeader>
      {selected && <RollbackPanel key={selected.id} m={selected} />}
      {error && <Notice tone="bad">{error}</Notice>}
      {data && <Logs data={data} />}
    </>
  )
}

function RollbackPanel({ m }: { m: MigrationDetail }) {
  const { actor } = useStore()
  const { busy, run } = useAction()
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const allowed = m.status === 'completed' || m.status === 'partial'
  const go = async () => {
    const ok = await run(() => api(`/migrations/${m.id}/rollback`, { actor, reason }), 'Migration rolled back')
    if (ok) setOpen(false)
  }
  return (
    <Panel className="mb-5" title={`Roll back #${m.id} ${m.name}`} description="Deletes only the target rows this migration inserted. Rows that were there before, or came from other migrations, are not touched.">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="destructive" disabled={!allowed || busy} onClick={() => setOpen(true)}><Undo2 />Roll back {m.inserted} records</Button>
        {!allowed && <span className="text-muted-foreground">{m.status === 'rolled_back' ? 'Already rolled back.' : 'Nothing has been written to the target.'}</span>}
      </div>
      <Confirm open={open} onClose={() => setOpen(false)} busy={busy} destructive disabled={reason.trim().length < 3} onConfirm={() => void go()}
        title={`Roll back ${m.name}?`} confirmLabel={`Delete ${m.inserted} records`} description="The migration is then closed. To run again, create a new migration.">
        <div className="grid gap-1.5"><Label htmlFor="reason">Reason</Label><Input id="reason" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></div>
      </Confirm>
    </Panel>
  )
}

const detail = (d: Record<string, unknown>) => Object.entries(d).filter(([, v]) => v !== null && v !== '')
  .map(([k, v]) => `${words(k)}: ${/hash/.test(k) ? String(v).slice(0, 12) : typeof v === 'boolean' ? (v ? 'yes' : 'no') : v}`).join(' · ')

function Logs({ data }: { data: HistoryData }) {
  const events = usePager(data.events, 15)
  return (
    <Panel title="History">
      <Tabs defaultValue="events">
        <TabsList className="max-w-full overflow-x-auto">
          <TabsTrigger value="events">Audit log ({data.events.length})</TabsTrigger><TabsTrigger value="runs">Executions ({data.runs.length})</TabsTrigger>
          <TabsTrigger value="approvals">Decisions ({data.approvals.length})</TabsTrigger><TabsTrigger value="rollbacks">Rollbacks ({data.rollbacks.length})</TabsTrigger>
        </TabsList>
        <TabsContent value="events">{!data.events.length ? <Empty>No events yet.</Empty> : <>
          <Table>
            <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Event</TableHead><TableHead>Migration</TableHead><TableHead>By</TableHead><TableHead>Details</TableHead></TableRow></TableHeader>
            <TableBody>{events.rows.map((e) => <TableRow key={e.id}><TableCell>{time(e.created_at)}</TableCell><TableCell className="font-medium">{words(e.event_type)}</TableCell><TableCell>{e.migration_name}</TableCell><TableCell>{e.actor}</TableCell><TableCell className="min-w-72 text-xs whitespace-normal text-muted-foreground">{detail(e.detail)}</TableCell></TableRow>)}</TableBody>
          </Table>{events.pager}</>}
        </TabsContent>
        <TabsContent value="runs">{data.runs.length ? <RunsTable runs={data.runs} /> : <Empty>No executions yet.</Empty>}</TabsContent>
        <TabsContent value="approvals">{!data.approvals.length ? <Empty>No decisions yet.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Migration</TableHead><TableHead>Version</TableHead><TableHead>Decision</TableHead><TableHead>Reviewer</TableHead><TableHead>Comment</TableHead><TableHead>Plan hash</TableHead></TableRow></TableHeader>
            <TableBody>{data.approvals.map((a) => <TableRow key={a.id}><TableCell>{time(a.decided_at)}</TableCell><TableCell>{a.migration_name}</TableCell><TableCell>v{a.plan_version}</TableCell><TableCell><StatusPill status={a.decision} /></TableCell><TableCell>{a.reviewer}</TableCell><TableCell className="whitespace-normal">{a.comment || '–'}</TableCell><TableCell><Hash value={a.plan_hash} /></TableCell></TableRow>)}</TableBody>
          </Table>)}
        </TabsContent>
        <TabsContent value="rollbacks">{!data.rollbacks.length ? <Empty>No rollbacks yet.</Empty> : (
          <Table>
            <TableHeader><TableRow><TableHead>Time</TableHead><TableHead>Migration</TableHead><TableHead className="text-right">Rows deleted</TableHead><TableHead className="text-right">Already gone</TableHead><TableHead>Other rows</TableHead><TableHead>Original target state</TableHead><TableHead>By</TableHead><TableHead>Reason</TableHead></TableRow></TableHeader>
            <TableBody>{data.rollbacks.map((b) => <TableRow key={b.id}><TableCell>{time(b.performed_at)}</TableCell><TableCell>{b.migration_name}</TableCell><TableCell className="text-right">{b.rows_deleted}</TableCell><TableCell className="text-right">{b.rows_already_absent}</TableCell>
              <TableCell><Pill tone={b.checksum_before === b.checksum_after ? 'good' : 'bad'}>{b.checksum_before === b.checksum_after ? 'Unchanged' : 'Changed'}</Pill></TableCell>
              <TableCell>{b.checksum_after === b.original_checksum ? <Pill tone="good">Restored exactly</Pill> : <Pill>Differs: other changes since</Pill>} <Hash value={b.checksum_after} /></TableCell>
              <TableCell>{b.performed_by}</TableCell><TableCell className="whitespace-normal">{b.reason}</TableCell></TableRow>)}</TableBody>
          </Table>)}
        </TabsContent>
      </Tabs>
    </Panel>
  )
}
