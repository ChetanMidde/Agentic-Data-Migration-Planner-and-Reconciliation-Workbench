import { ArrowRight } from 'lucide-react'
import type { FieldError, Issue, Mapping, PlanContent, Row, Schemas, Severity } from '@/lib/api'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Chain, Empty, Pill, Value, words, type Tone } from './common'

const SEVERITY: Record<Severity, Tone> = { low: 'neutral', medium: 'warn', high: 'bad' }

export function RiskList({ risks }: { risks: PlanContent['risks'] }) {
  if (!risks.length) return <Empty>No risks recorded.</Empty>
  const order = { high: 0, medium: 1, low: 2 }
  return (
    <ul className="divide-y">
      {[...risks].sort((a, b) => order[a.severity] - order[b.severity]).map((r, i) => (
        <li key={i} className="flex items-start gap-3 py-2 first:pt-0 last:pb-0">
          <span className="w-16 shrink-0"><Pill tone={SEVERITY[r.severity]}>{words(r.severity)}</Pill></span>
          <span>{r.target_field && <code className="mr-1.5 font-mono text-xs">{r.target_field}</code>}{r.message}</span>
        </li>
      ))}
    </ul>
  )
}

export function IssueList({ issues }: { issues: Issue[] }) {
  if (!issues.length) return null
  return (
    <ul className="space-y-1">
      {issues.map((i, n) => (
        <li key={n} className="flex items-start gap-2">
          <Pill tone={i.level === 'error' ? 'bad' : 'neutral'}>{i.level === 'error' ? 'Blocks approval' : 'Note'}</Pill>
          <span>{i.message}</span>
        </li>
      ))}
    </ul>
  )
}

export function MappingTable({ mappings, schemas }: { mappings: Mapping[]; schemas: Schemas }) {
  const byTarget = new Map(mappings.map((m) => [m.target_field, m]))
  return (
    <Table>
      <TableHeader>
        <TableRow><TableHead>Source field</TableHead><TableHead>Transformations, in order</TableHead><TableHead /><TableHead>Target field</TableHead></TableRow>
      </TableHeader>
      <TableBody>
        {schemas.target.fields.map((f) => {
          const m = byTarget.get(f.name)
          return (
            <TableRow key={f.name}>
              <TableCell>{m ? m.source_field ? <code className="font-mono text-xs">{m.source_field}</code> : <span className="text-muted-foreground">Constant</span> : <span className="text-muted-foreground">Not mapped</span>}</TableCell>
              <TableCell>{m && <Chain steps={m.transformations} />}</TableCell>
              <TableCell>{m && <ArrowRight className="size-4 text-muted-foreground" aria-hidden />}</TableCell>
              <TableCell><code className="font-mono text-xs">{f.name}</code><div className="text-xs text-muted-foreground">{f.type}{f.required ? ', required' : ''}</div></TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}

export type Inspected = { source_record_id: string; source: Row; target?: Row; errors: FieldError[] }

export function RecordDialog({ record, onClose }: { record: Inspected | null; onClose: () => void }) {
  return (
    <Dialog open={!!record} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        {record && (
          <>
            <DialogHeader>
              <DialogTitle>Record {record.source_record_id}</DialogTitle>
              <DialogDescription>{record.errors.length ? `${record.errors.length} field ${record.errors.length === 1 ? 'error' : 'errors'}` : 'Accepted with no errors'}</DialogDescription>
            </DialogHeader>
            {record.errors.map((e, i) => (
              <div key={i} className="rounded-lg bg-red-50 p-3 ring-1 ring-red-200 ring-inset">
                <div className="font-medium text-red-900">{words(e.code)} in {e.target_field}</div>
                <p className="mt-0.5">{e.message}</p>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
                  <dt className="text-muted-foreground">Source field</dt><dd>{e.source_field ?? 'None'}</dd>
                  <dt className="text-muted-foreground">Source value</dt><dd><Value v={e.source_value} /></dd>
                  <dt className="text-muted-foreground">Value when it failed</dt><dd><Value v={e.transformed_value} /></dd>
                  {e.failed_step && <><dt className="text-muted-foreground">Failed at</dt><dd>{words(e.failed_step)}</dd></>}
                </dl>
              </div>
            ))}
            <div className="grid gap-4 sm:grid-cols-2">
              <Fields title="Source record" row={record.source} bad={record.errors.map((e) => e.source_field)} />
              {record.target && <Fields title="Transformed record" row={record.target} bad={record.errors.map((e) => e.target_field)} />}
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

function Fields({ title, row, bad }: { title: string; row: Row; bad: (string | null)[] }) {
  return (
    <div>
      <h3 className="mb-1 font-medium">{title}</h3>
      <dl className="divide-y rounded-lg border">
        {Object.entries(row).map(([k, v]) => (
          <div key={k} className={`flex justify-between gap-3 px-3 py-1.5 ${bad.includes(k) ? 'bg-red-50' : ''}`}>
            <dt className="font-mono text-xs text-muted-foreground">{k}</dt>
            <dd className="text-right break-all"><Value v={v} /></dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
