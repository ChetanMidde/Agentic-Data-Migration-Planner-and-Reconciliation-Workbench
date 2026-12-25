import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, type AgentRun, type ApiError, type MigrationDetail, type Planner } from './api'
import { useStore } from './store'

export type Job = {
  migrationId: number
  migrationName: string
  planner: Planner
  startedAt: number
  finishedAt?: number
  lastRunId: number
  status: 'running' | 'ready' | 'failed'
  code?: string
  message?: string
}
type Planning = { job: Job | null; start: (m: Pick<MigrationDetail, 'id' | 'name'>, planner: Planner) => void; dismiss: () => void }

const KEY = 'dataflow.planning'
const GIVE_UP = 15 * 60_000
const Context = createContext<Planning | null>(null)

export function usePlanning() {
  const planning = useContext(Context)
  if (!planning) throw new Error('usePlanning must be used inside PlanningProvider')
  return planning
}

function restore(): Job | null {
  try {
    const job = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Job | null
    return job?.status === 'running' ? job : null
  } catch {
    return null
  }
}

export function PlanningProvider({ children }: { children: ReactNode }) {
  const { actor, refresh } = useStore()
  const [job, setJob] = useState<Job | null>(restore)
  const reloaded = useRef(job)
  const running = useRef(job !== null)

  useEffect(() => {
    if (job) sessionStorage.setItem(KEY, JSON.stringify(job))
    else sessionStorage.removeItem(KEY)
  }, [job])

  const finish = useCallback((result: Pick<Job, 'status' | 'code' | 'message'>) => {
    running.current = false
    setJob((j) => j && { ...j, ...result, finishedAt: Date.now() })
    refresh()
  }, [refresh])

  const start = useCallback<Planning['start']>((m, planner) => {
    if (running.current) return
    running.current = true
    const base: Job = { migrationId: m.id, migrationName: m.name, planner, startedAt: Date.now(), lastRunId: 0, status: 'running' }
    setJob(base)
    void (async () => {
      try {
        const runs = await api<AgentRun[]>(`/migrations/${m.id}/agent-runs`)
        setJob({ ...base, lastRunId: runs[0]?.id ?? 0 })
        await api(`/migrations/${m.id}/propose`, { actor, planner })
        finish({ status: 'ready' })
      } catch (e) {
        finish({ status: 'failed', code: (e as ApiError).code, message: (e as Error).message })
      }
    })()
  }, [actor, finish])

  useEffect(() => {
    const old = reloaded.current
    if (!old) return
    let active = true
    const check = async () => {
      const runs = await api<AgentRun[]>(`/migrations/${old.migrationId}/agent-runs`).catch(() => [])
      if (!active) return
      const run = runs.find((r) => r.id > old.lastRunId)
      const lost = Date.now() - old.startedAt > GIVE_UP
      if (!run && !lost) return
      active = false
      clearInterval(timer)
      reloaded.current = null
      if (run?.status === 'succeeded') finish({ status: 'ready' })
      else finish({ status: 'failed', message: run?.error ?? 'No result arrived. The backend may have been restarted.' })
    }
    const timer = setInterval(() => void check(), 3000)
    void check()
    return () => { active = false; clearInterval(timer) }
  }, [finish])

  const dismiss = useCallback(() => { if (!running.current) setJob(null) }, [])
  return <Context.Provider value={{ job, start, dismiss }}>{children}</Context.Provider>
}
