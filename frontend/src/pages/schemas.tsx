import { useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Loader2, Upload } from 'lucide-react'
import { api, type Field, type Profile, type Row, type SourceItem } from '@/lib/api'
import { useAction, useLoad, useStore } from '@/lib/store'
import { Notice, PageHeader, Panel, Picker, Pill, Value } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const SIZE = 15

function rules(f: Field) {
  return [
    f.unique && 'unique',
    f.min !== undefined && f.max !== undefined ? `${f.min} to ${f.max}` : f.min !== undefined ? `at least ${f.min}` : null,
    f.enum && `one of ${f.enum.join(', ')}`,
    f.format === 'email' && 'email address',
    f.format === 'country' && 'two uppercase letters',
    f.max_length && `up to ${f.max_length} characters`,
  ].filter(Boolean).join('; ')
}

function Records({ side }: { side: 'source' | 'target' }) {
  const [offset, setOffset] = useState(0)
  const { data, error } = useLoad<{ total: number; records: Row[] }>(`/records/${side}?offset=${offset}&limit=${SIZE}`)
  if (error) return <Notice tone="bad">{error}</Notice>
  if (!data?.records.length) return null
  const columns = Object.keys(data.records[0])
  return (
    <>
      <Table>
        <TableHeader><TableRow>{columns.map((c) => <TableHead key={c} className="font-mono text-xs">{c}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{data.records.map((r) => <TableRow key={String(r[columns[0]])}>{columns.map((c) => <TableCell key={c}><Value v={r[c]} /></TableCell>)}</TableRow>)}</TableBody>
      </Table>
      <div className="mt-3 flex items-center justify-end gap-2 text-muted-foreground">
        {offset + 1}–{offset + data.records.length} of {data.total}
        <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={offset === 0} onClick={() => setOffset(offset - SIZE)}><ChevronLeft /></Button>
        <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={offset + SIZE >= data.total} onClick={() => setOffset(offset + SIZE)}><ChevronRight /></Button>
      </div>
    </>
  )
}

function SourcePicker() {
  const { actor, config } = useStore()
  const { busy, run } = useAction()
  const { data } = useLoad<SourceItem[]>('/sources')
  const input = useRef<HTMLInputElement>(null)
  const active = data?.find((s) => s.is_active)
  const upload = (file: File) => run(() => api(`/sources?${new URLSearchParams({ file_name: file.name, actor })}`, file), `${file.name} is now the source for new migrations`)
  return (
    <Panel className="mb-5" title="Source data" description={`Choose one of the samples, or upload your own customers as a CSV with a header row, up to ${config?.max_source_records.toLocaleString()} records. New migrations use the dataset selected here; existing ones keep theirs.`}>
      <div className="flex flex-wrap items-center gap-3">
        {data && active && (
          <Picker label="Source dataset" className="w-80 max-w-full" disabled={busy} value={String(active.id)}
            onChange={(v) => void run(() => api('/sources/select', { dataset_id: v === 'null' ? null : Number(v), actor }), 'Source changed')}
            options={data.map((s) => ({ value: String(s.id), label: `${s.name} (${s.record_count} records${s.is_sample ? ', sample' : ''})` }))} />
        )}
        <input ref={input} type="file" accept=".csv,text/csv" className="hidden" aria-label="CSV file"
          onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void upload(file) }} />
        <Button disabled={busy} onClick={() => input.current?.click()}>{busy ? <Loader2 className="animate-spin" /> : <Upload />}Upload CSV</Button>
      </div>
    </Panel>
  )
}

export default function SchemasPage() {
  const { schemas } = useStore()
  const { data: profile } = useLoad<Profile[]>('/profile')
  if (!schemas) return null
  const stats = new Map(profile?.map((p) => [p.field, p]))
  return (
    <>
      <PageHeader title="Schema inspector" description="The source and target structures, with a profile of the real source values." />
      <SourcePicker />
      <div className="mb-5 grid gap-5 xl:grid-cols-2">
        <Panel title={`Source: ${schemas.source.name}`} description={`${schemas.source.description} ${schemas.source.record_count} records.`}>
          <Table>
            <TableHeader><TableRow><TableHead>Field</TableHead><TableHead>Type</TableHead><TableHead className="text-right">Blank</TableHead><TableHead className="text-right">Distinct</TableHead><TableHead>Example</TableHead></TableRow></TableHeader>
            <TableBody>
              {schemas.source.fields.map((f) => {
                const p = stats.get(f.name)
                return (
                  <TableRow key={f.name}>
                    <TableCell><div className="font-mono text-xs">{f.name}</div><div className="max-w-64 text-xs whitespace-normal text-muted-foreground">{f.description}</div></TableCell>
                    <TableCell>{f.type}</TableCell>
                    <TableCell className="text-right tabular-nums">{p?.blank}</TableCell>
                    <TableCell className="text-right tabular-nums">{p?.distinct}</TableCell>
                    <TableCell>{p && <Value v={p.examples[0]} />}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </Panel>
        <Panel title={`Target: ${schemas.target.name}`} description={`${schemas.target.description} ${schemas.target.record_count} records.`}>
          <Table>
            <TableHeader><TableRow><TableHead>Field</TableHead><TableHead>Type</TableHead><TableHead>Required</TableHead><TableHead>Rules</TableHead></TableRow></TableHeader>
            <TableBody>
              {schemas.target.fields.map((f) => (
                <TableRow key={f.name}>
                  <TableCell><div className="font-mono text-xs">{f.name}</div><div className="text-xs whitespace-normal text-muted-foreground">{f.description}</div></TableCell>
                  <TableCell>{f.type}</TableCell>
                  <TableCell>{f.required ? <Pill tone="info">Required</Pill> : <span className="text-muted-foreground">Optional</span>}</TableCell>
                  <TableCell className="whitespace-normal text-muted-foreground">{rules(f) || '–'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Panel>
      </div>
      <Panel title="Records">
        <Tabs defaultValue="source">
          <TabsList><TabsTrigger value="source">Source</TabsTrigger><TabsTrigger value="target">Target</TabsTrigger></TabsList>
          <TabsContent value="source"><Records key={schemas.source.name} side="source" /></TabsContent>
          <TabsContent value="target"><Records side="target" /></TabsContent>
        </Tabs>
      </Panel>
    </>
  )
}
