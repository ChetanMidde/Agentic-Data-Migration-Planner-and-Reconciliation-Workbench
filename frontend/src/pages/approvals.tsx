import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, X } from 'lucide-react'
import { api, type MigrationDetail, type PlanVersion } from '@/lib/api'
import { useAction, useStore } from '@/lib/store'
import { Confirm, Hash, Notice, OriginPill, PageHeader, Panel, StatusPill, time } from '@/components/common'
import { WithPlan } from '@/components/gate'
import { IssueList, MappingTable, RiskList } from '@/components/plan'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

export default function Approvals() {
  const { migrations, selected, select } = useStore()
  const waiting = migrations.filter((m) => m.status === 'pending_approval' && m.id !== selected?.id)
  return (
    <>
      <PageHeader title="Approval center" description="Nothing runs until a person approves this exact plan version." />
      {waiting.length > 0 && (
        <Panel title="Other plans awaiting approval" className="mb-5">
          <ul className="flex flex-wrap gap-2">{waiting.map((m) => <li key={m.id}><Button variant="outline" size="sm" onClick={() => select(m.id)}>#{m.id} {m.name}, version {m.current_version}</Button></li>)}</ul>
        </Panel>
      )}
      <WithPlan>{(m, plan) => <Review key={plan.id} m={m} plan={plan} />}</WithPlan>
    </>
  )
}

function Review({ m, plan }: { m: MigrationDetail; plan: PlanVersion }) {
  const { schemas, actor } = useStore()
  const { busy, run } = useAction()
  const [asking, setAsking] = useState<'approved' | 'rejected' | null>(null)
  const [comment, setComment] = useState('')
  if (!schemas) return null
  const errors = plan.issues?.filter((i) => i.level === 'error') ?? []
  const questions = plan.content.clarification_questions
  const open = questions.filter((q) => !m.answers.some((a) => a.question === q.question))
  const decide = async () => {
    await run(() => api(`/migrations/${m.id}/decision`, { version: plan.version, plan_hash: plan.content_hash, decision: asking, reviewer: actor, comment }),
      asking === 'approved' ? `Version ${plan.version} approved` : `Version ${plan.version} rejected`)
    setAsking(null)
  }
  return (
    <>
      <Panel className="mb-5" title={`${m.name}, version ${plan.version}`} description={plan.content.summary}
        action={<span className="flex flex-wrap justify-end gap-2"><OriginPill origin={plan.origin} model={plan.model} /><StatusPill status={plan.status} /></span>}>
        <p className="mb-4 text-muted-foreground">Created by {plan.created_by}, {time(plan.created_at)}. Content hash <Hash value={plan.content_hash} /></p>
        {errors.length > 0 && <Notice tone="bad"><IssueList issues={errors} /></Notice>}
        {plan.approval ? (
          <Notice tone={plan.approval.decision === 'approved' ? 'good' : 'bad'}>
            {plan.approval.decision === 'approved' ? 'Approved' : 'Rejected'} by {plan.approval.reviewer}, {time(plan.approval.decided_at)}.{plan.approval.comment && ` “${plan.approval.comment}”`}
          </Notice>
        ) : (
          <>
            <Label htmlFor="comment" className="mb-1.5">Comment (optional)</Label>
            <Textarea id="comment" className="mb-3 max-w-2xl" maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} />
            <div className="flex flex-wrap items-center gap-2">
              <Button disabled={busy || errors.length > 0} onClick={() => setAsking('approved')}><Check />Approve version {plan.version}</Button>
              <Button variant="destructive" disabled={busy} onClick={() => setAsking('rejected')}><X />Reject</Button>
              <Button variant="outline" nativeButton={false} render={<Link to="/mapping" />}>Edit mappings</Button>
            </div>
          </>
        )}
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Mappings"><MappingTable mappings={plan.content.mappings} schemas={schemas} /></Panel>
        <div className="space-y-5">
          <Panel title="Risks" description={plan.origin === 'user' ? 'Carried over from the last generated proposal.' : undefined}><RiskList risks={plan.content.risks} /></Panel>
          <Panel title="Clarification questions" description={`${open.length} of ${questions.length} unanswered`}>
            <ul className="divide-y">
              {questions.map((q) => {
                const a = m.answers.find((x) => x.question === q.question)
                return <li key={q.question} className="py-2 first:pt-0 last:pb-0">{q.question}<div className="text-muted-foreground">{a ? `${a.answer} (${a.answered_by})` : 'Not answered'}</div></li>
              })}
            </ul>
          </Panel>
        </div>
      </div>
      <Confirm open={asking !== null} onClose={() => setAsking(null)} busy={busy} onConfirm={() => void decide()} destructive={asking === 'rejected'}
        title={asking === 'approved' ? `Approve version ${plan.version}?` : `Reject version ${plan.version}?`} confirmLabel={asking === 'approved' ? 'Approve' : 'Reject'}
        description={asking === 'approved' ? `This lets ${m.name} write to the target.${open.length ? ` ${open.length} questions are still unanswered.` : ''} Any later edit needs a new approval.` : 'The plan cannot run. Edit it or generate a new proposal to continue.'} />
    </>
  )
}
