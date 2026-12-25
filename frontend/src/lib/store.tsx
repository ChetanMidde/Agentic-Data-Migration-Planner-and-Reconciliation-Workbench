import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type Config, type Migration, type MigrationDetail, type Schemas } from './api'

type Store = {
  config: Config | null
  schemas: Schemas | null
  migrations: Migration[]
  selected: MigrationDetail | null
  ready: boolean
  error: string | null
  actor: string
  tick: number
  setActor: (name: string) => void
  select: (id: number) => void
  refresh: () => void
}
const Context = createContext<Store | null>(null)

export function useStore() {
  const store = useContext(Context)
  if (!store) throw new Error('useStore must be used inside StoreProvider')
  return store
}

export function useLoad<T>(path: string | null) {
  const { tick } = useStore()
  const [state, setState] = useState<{ path: string | null; data: T | null; error: string | null }>({ path: null, data: null, error: null })
  useEffect(() => {
    if (!path) return
    let active = true
    api<T>(path).then(
      (data) => active && setState({ path, data, error: null }),
      (e: Error) => active && setState({ path, data: null, error: e.message }),
    )
    return () => { active = false }
  }, [path, tick])
  const current = state.path === path
  return { data: current ? state.data : null, error: current ? state.error : null, loading: !!path && !current }
}

export function useAction() {
  const { refresh } = useStore()
  const [busy, setBusy] = useState(false)
  const run = async (work: () => Promise<unknown>, success?: string) => {
    setBusy(true)
    try {
      await work()
      if (success) toast.success(success)
      return true
    } catch (e) {
      toast.error((e as Error).message, { duration: 8000 })
      return false
    } finally {
      setBusy(false)
      refresh()
    }
  }
  return { busy, run }
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [tick, setTick] = useState(0)
  const [config, setConfig] = useState<Config | null>(null)
  const [schemas, setSchemas] = useState<Schemas | null>(null)
  const [migrations, setMigrations] = useState<Migration[]>([])
  const [selected, setSelected] = useState<MigrationDetail | null>(null)
  const [selectedId, setSelectedId] = useState(() => Number(localStorage.getItem('dataflow.migration')) || null)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [actor, setActorState] = useState(() => localStorage.getItem('dataflow.actor') || 'Local user')

  const refresh = useCallback(() => setTick((t) => t + 1), [])
  const select = useCallback((id: number) => {
    localStorage.setItem('dataflow.migration', String(id))
    setSelectedId(id)
  }, [])
  const setActor = useCallback((name: string) => {
    const value = name.trim() || 'Local user'
    localStorage.setItem('dataflow.actor', value)
    setActorState(value)
  }, [])

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const [cfg, sch, list] = await Promise.all([
          api<Config>('/config'), api<Schemas>('/schemas'), api<Migration[]>('/migrations')])
        const id = list.some((m) => m.id === selectedId) ? selectedId : (list[0]?.id ?? null)
        const detail = id ? await api<MigrationDetail>(`/migrations/${id}`) : null
        if (!active) return
        setConfig(cfg)
        setSchemas(sch)
        setMigrations(list)
        setSelected(detail)
        setError(null)
      } catch (e) {
        if (active) setError((e as Error).message)
      } finally {
        if (active) setReady(true)
      }
    }
    void load()
    return () => { active = false }
  }, [tick, selectedId])

  return (
    <Context.Provider value={{ config, schemas, migrations, selected, ready, error, actor, tick, setActor, select, refresh }}>
      {children}
    </Context.Provider>
  )
}
