import { useState } from 'react'
import type { Mapping, PlanVersion } from '@/lib/api'
import { useLoad, useStore } from '@/lib/store'
import { Chain, Empty, Hash, Notice, OriginPill, PageHeader, Panel, Picker, Pill, StatusPill, time } from '@/components/common'
import { WithPlan } from '@/components/gate'
import { MappingTable } from '@/components/plan'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

export default function Plans() {
  return (
    <>
      <PageHeader title="Plan versions" description="Every version is kept unchanged. Approvals refer to one version and its content hash." />
      <WithPlan>{(m) => <Versions id={m.id} />}</WithPlan>
    </>
  )
}

function Versions({ id }: { id: number }) {
  const { schemas } = useStore()
  const { data, error } = useLoad<PlanVersion[]>(`/migrations/${id}/versions`)
  const [viewed, setViewed] = useState<number | null>(null)
  const [base, setBase] = useState<number | null>(null)
  if (error) return <Notice tone="bad">{error}</Notice>
  if (!data?.length || !schemas) return null
  const version = data.find((v) => v.version === viewed) ?? data[0]
  const other = data.find((v) => v.version === base && v !== version) ?? data.find((v) => v.version === version.version - 1)
  return (
    <>
      <Panel title="History" className="mb-5">
        <Table>
          <TableHeader><TableRow><TableHead>Version</TableHead><TableHead>Status</TableHead><TableHead>Origin</TableHead><TableHead>Created</TableHead><TableHead>Note</TableHead><TableHead>Decision</TableHead><TableHead>Content hash</TableHead><TableHead /></TableRow></TableHeader>
          <TableBody>
            {data.map((v) => (
              <TableRow key={v.id} data-state={v === version ? 'selected' : undefined}>
                <TableCell className="font-medium">v{v.version}</TableCell>
                <TableCell><StatusPill status={v.status} /></TableCell>
                <TableCell><OriginPill origin={v.origin} model={v.model} /></TableCell>
                <TableCell>{v.created_by}<div className="text-xs text-muted-foreground">{time(v.created_at)}</div></TableCell>
                <TableCell className="max-w-56 whitespace-normal">{v.change_note || '–'}</TableCell>
                <TableCell>{v.approval ? <>{v.approval.decision === 'approved' ? 'Approved' : 'Rejected'} by {v.approval.reviewer}<div className="text-xs text-muted-foreground">{time(v.approval.decided_at)}</div></> : '–'}</TableCell>
                <TableCell><Hash value={v.content_hash} /></TableCell>
                <TableCell><Button size="sm" variant="outline" disabled={v === version} onClick={() => setViewed(v.version)}>View</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title={`Mappings in version ${version.version}`}><MappingTable mappings={version.content.mappings} schemas={schemas} /></Panel>
        <Panel title="Compare versions" action={data.length > 1 && other ? (
          <Picker label="Compare with" value={String(other.version)} onChange={(v) => setBase(Number(v))} options={data.filter((v) => v !== version).map((v) => ({ value: String(v.version), label: `Against version ${v.version}` }))} />
        ) : undefined}>
          {other ? <Diff from={other} to={version} /> : <Empty>There is no earlier version to compare with.</Empty>}
        </Panel>
      </div>
    </>
  )
}

const key = (m?: Mapping) => m && JSON.stringify([m.source_field, m.transformations])

function Diff({ from, to }: { from: PlanVersion; to: PlanVersion }) {
  const a = new Map(from.content.mappings.map((m) => [m.target_field, m]))
  const b = new Map(to.content.mappings.map((m) => [m.target_field, m]))
  const changed = [...new Set([...a.keys(), ...b.keys()])].filter((t) => key(a.get(t)) !== key(b.get(t)))
  if (!changed.length) return <Empty>Versions {from.version} and {to.version} have the same mappings.</Empty>
  const cell = (m?: Mapping) => m ? <><code className="font-mono text-xs">{m.source_field ?? 'Constant'}</code><Chain steps={m.transformations} /></> : <span className="text-muted-foreground">Not mapped</span>
  return (
    <Table>
      <TableHeader><TableRow><TableHead>Target field</TableHead><TableHead>Version {from.version}</TableHead><TableHead>Version {to.version}</TableHead></TableRow></TableHeader>
      <TableBody>
        {changed.map((t) => (
          <TableRow key={t}>
            <TableCell className="align-top"><code className="font-mono text-xs">{t}</code><div className="mt-1"><Pill tone={!a.has(t) ? 'good' : !b.has(t) ? 'bad' : 'info'}>{!a.has(t) ? 'Added' : !b.has(t) ? 'Removed' : 'Changed'}</Pill></div></TableCell>
            <TableCell className="align-top">{cell(a.get(t))}</TableCell>
            <TableCell className="align-top">{cell(b.get(t))}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
