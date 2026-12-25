import { useEffect, useState } from 'react'
import { CheckCircle2, ChevronDown, ChevronUp, Loader2, X, XCircle } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { usePlanning } from '@/lib/planning'
import { useStore } from '@/lib/store'
import { Button } from '@/components/ui/button'

const NAMES = { openai: 'ChatGPT agent', gemini: 'Gemini agent', rules: 'Rule-based planner' }

function Elapsed({ from, to }: { from: number; to?: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (to) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [to])
  const s = Math.max(0, Math.floor(((to ?? now) - from) / 1000))
  return <span className="tabular-nums">{Math.floor(s / 60)}:{String(s % 60).padStart(2, '0')}</span>
}

export function PlannerPopup() {
  const { job, start, dismiss } = usePlanning()
  const { select } = useStore()
  const navigate = useNavigate()
  const [small, setSmall] = useState(false)
  if (!job) return null
  const running = job.status === 'running'
  const kept = job.code === 'stale_version'
  const title = running ? 'Generating plan…' : job.status === 'ready' ? 'Plan ready' : kept ? 'New plan discarded' : 'Plan failed'
  const view = () => {
    select(job.migrationId)
    navigate('/mapping')
    dismiss()
  }
  return (
    <section aria-label="Plan progress" className="fixed right-4 bottom-4 z-40 w-80 max-w-[calc(100vw-2rem)] rounded-xl border bg-card text-sm shadow-lg">
      <div className="flex items-center gap-2 py-2 pr-2 pl-4">
        {running ? <Loader2 className="size-4 shrink-0 animate-spin text-primary" aria-hidden />
          : job.status === 'ready' ? <CheckCircle2 className="size-4 shrink-0 text-emerald-700" aria-hidden />
            : <XCircle className="size-4 shrink-0 text-red-700" aria-hidden />}
        <span role="status" className="font-medium">{title}</span>
        <span className="ml-auto text-muted-foreground"><Elapsed from={job.startedAt} to={job.finishedAt} /></span>
        <Button variant="ghost" size="icon-sm" aria-expanded={!small} aria-label={small ? 'Expand plan progress' : 'Shrink plan progress'} onClick={() => setSmall(!small)}>{small ? <ChevronUp /> : <ChevronDown />}</Button>
        {!running && <Button variant="ghost" size="icon-sm" aria-label="Close plan progress" onClick={dismiss}><X /></Button>}
      </div>
      {!small && (
        <div className="space-y-3 border-t px-4 py-3">
          <div>
            <div className="font-medium break-words">#{job.migrationId} {job.migrationName}</div>
            <div className="text-muted-foreground">{NAMES[job.planner]}</div>
          </div>
          {running && <p className="text-muted-foreground">You can keep using other pages.{job.planner !== 'rules' && ' This usually takes a minute or two.'}</p>}
          {job.status === 'failed' && (
            <p className="max-h-40 overflow-y-auto break-words">{kept ? 'You saved changes to this plan while the new one was being made, so your changes were kept.' : job.message}</p>
          )}
          {job.status === 'ready' && <Button size="sm" onClick={view}>View plan</Button>}
          {job.status === 'failed' && <Button size="sm" variant="outline" onClick={() => start({ id: job.migrationId, name: job.migrationName }, job.planner)}>Try again</Button>}
        </div>
      )}
    </section>
  )
}
