import { useState } from 'react'
import { Download } from 'lucide-react'
import type { MigrationDetail, QuarantineRow } from '@/lib/api'
import { useLoad } from '@/lib/store'
import { Empty, Notice, PageHeader, Panel, Picker, words } from '@/components/common'
import { WithMigration } from '@/components/gate'
import { RejectedTable } from '@/components/records'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

export default function Quarantine() {
  return (
    <>
      <PageHeader title="Quarantine" description="Records the execution refused to insert, with the exact field and value that failed." />
      <WithMigration>{(m) => <Body m={m} />}</WithMigration>
    </>
  )
}

const cell = (v: unknown) => `"${String(v ?? '').replace(/^(?=[=+\-@\t\r])/, "'").replaceAll('"', '""')}"`

function exportCsv(m: MigrationDetail, rows: QuarantineRow[]) {
  const lines = [['source_record_id', 'error_code', 'target_field', 'source_field', 'source_value', 'message'],
    ...rows.flatMap((r) => r.errors.map((e) => [r.source_record_id, e.code, e.target_field, e.source_field, e.source_value, e.message]))]
  const url = URL.createObjectURL(new Blob(['\ufeff' + lines.map((l) => l.map(cell).join(',')).join('\r\n')], { type: 'text/csv' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: `quarantine-migration-${m.id}.csv` })
  a.click()
  URL.revokeObjectURL(url)
}

function Body({ m }: { m: MigrationDetail }) {
  const { data, error } = useLoad<QuarantineRow[]>(`/migrations/${m.id}/quarantine`)
  const [code, setCode] = useState('')
  const [text, setText] = useState('')
  if (error) return <Notice tone="bad">{error}</Notice>
  if (!data) return null
  if (!data.length) return <Empty>{m.attempts ? 'No records were quarantined.' : 'Records appear here after the migration has been executed.'}</Empty>
  const codes = [...new Set(data.flatMap((r) => r.errors.map((e) => e.code)))].sort()
  const needle = text.trim().toLowerCase()
  const shown = data.filter((r) => (!code || r.errors.some((e) => e.code === code))
    && (!needle || r.source_record_id.toLowerCase().includes(needle) || Object.values(r.source).some((v) => String(v ?? '').toLowerCase().includes(needle))))
  return (
    <>
      {m.status === 'rolled_back' && <Notice tone="neutral">This migration was rolled back. Its quarantine is kept as a record.</Notice>}
      <Panel title={`${shown.length} of ${data.length} records`} action={<Button variant="outline" disabled={!shown.length} onClick={() => exportCsv(m, shown)}><Download />Export CSV</Button>}>
        <div className="mb-3 flex flex-wrap gap-2">
          <Input aria-label="Search records" className="w-64" placeholder="Search ID or any source value" value={text} onChange={(e) => setText(e.target.value)} />
          <Picker label="Error type" className="w-52" value={code} onChange={setCode} options={[{ value: '', label: 'All error types' }, ...codes.map((c) => ({ value: c, label: words(c) }))]} />
        </div>
        <RejectedTable key={code + needle} records={shown} empty="No records match these filters." />
      </Panel>
    </>
  )
}
