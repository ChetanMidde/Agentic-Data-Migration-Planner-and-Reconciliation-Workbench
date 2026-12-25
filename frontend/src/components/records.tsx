import { useState } from 'react'
import type { FieldError } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Empty, Pill, Value, usePager, words } from './common'
import { RecordDialog, type Inspected } from './plan'

const DUPLICATE = ['duplicate_in_source', 'duplicate_in_target']
export const CodePill = ({ code }: { code: string }) => <Pill tone={DUPLICATE.includes(code) ? 'neutral' : 'bad'}>{words(code)}</Pill>

export function RejectedTable({ records, empty }: { records: Inspected[]; empty: string }) {
  const [open, setOpen] = useState<Inspected | null>(null)
  const { rows, pager } = usePager(records)
  if (!records.length) return <Empty>{empty}</Empty>
  return (
    <>
      <Table>
        <TableHeader>
          <TableRow><TableHead>Record</TableHead><TableHead>Error</TableHead><TableHead>Target field</TableHead><TableHead>Source value</TableHead><TableHead>Explanation</TableHead><TableHead /></TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => {
            const e: FieldError = r.errors[0]
            return (
              <TableRow key={r.source_record_id}>
                <TableCell className="font-mono text-xs">{r.source_record_id}</TableCell>
                <TableCell><CodePill code={e.code} />{r.errors.length > 1 && <span className="ml-1.5 text-xs text-muted-foreground">+{r.errors.length - 1} more</span>}</TableCell>
                <TableCell className="font-mono text-xs">{e.target_field}</TableCell>
                <TableCell><Value v={e.source_value} /></TableCell>
                <TableCell className="min-w-60 whitespace-normal">{e.message}</TableCell>
                <TableCell className="text-right"><Button variant="outline" size="sm" aria-label={`Inspect ${r.source_record_id}`} onClick={() => setOpen(r)}>Inspect</Button></TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
      {pager}
      <RecordDialog record={open} onClose={() => setOpen(null)} />
    </>
  )
}
