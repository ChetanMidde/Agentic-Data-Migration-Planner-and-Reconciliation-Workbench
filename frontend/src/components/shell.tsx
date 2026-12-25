import { useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowLeftRight, BadgeCheck, FlaskConical, GitBranch, History, LayoutDashboard, Loader2, Menu, Play, Plus, Scale, ShieldAlert, TableProperties,
} from 'lucide-react'
import { api, type Migration } from '@/lib/api'
import { useAction, useStore } from '@/lib/store'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { Notice, Picker, StatusPill } from './common'
import { PlannerPopup } from './planner-popup'

const NAV = [
  ['/', 'Dashboard', LayoutDashboard],
  ['/schemas', 'Schema inspector', TableProperties],
  ['/mapping', 'Mapping workbench', ArrowLeftRight],
  ['/plans', 'Plan versions', GitBranch],
  ['/approvals', 'Approval center', BadgeCheck],
  ['/dry-run', 'Dry run', FlaskConical],
  ['/execution', 'Execution', Play],
  ['/reconciliation', 'Reconciliation', Scale],
  ['/quarantine', 'Quarantine', ShieldAlert],
  ['/history', 'Audit and rollback', History],
] as const

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="px-5 py-5">
        <div className="font-semibold text-white">DataFlow AI</div>
        <div className="text-xs">Migration planner and reconciliation</div>
      </div>
      <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-3">
        {NAV.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === '/'} onClick={onNavigate}
            className={({ isActive }) => cn(
              'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm outline-none hover:bg-sidebar-accent hover:text-white focus-visible:ring-2 focus-visible:ring-white/60',
              isActive && 'bg-sidebar-accent font-medium text-white')}>
            <Icon className="size-4" aria-hidden />{label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

export function NewMigration() {
  const { actor, select, schemas } = useStore()
  const { busy, run } = useAction()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const create = () => run(async () => {
    const m = await api<Migration>('/migrations', { name, actor })
    select(m.id)
    setOpen(false)
    setName('')
    navigate('/mapping')
  }, 'Migration created')
  return (
    <>
      <Button onClick={() => setOpen(true)}><Plus />New migration</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <form onSubmit={(e) => { e.preventDefault(); void create() }} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>New migration</DialogTitle>
              <DialogDescription>Moves {schemas?.source.name} ({schemas?.source.record_count} records) into customers. To use other data, upload a CSV in the Schema inspector first.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-1.5">
              <Label htmlFor="migration-name">Name</Label>
              <Input id="migration-name" value={name} maxLength={120} autoFocus placeholder="CRM cutover, first pass" onChange={(e) => setName(e.target.value)} />
            </div>
            <DialogFooter><Button type="submit" disabled={busy || !name.trim()}>Create migration</Button></DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}

export function Shell() {
  const { migrations, selected, select, actor, setActor, ready, error, refresh } = useStore()
  const [menu, setMenu] = useState(false)
  const { pathname } = useLocation()
  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="fixed inset-y-0 left-0 hidden w-60 lg:block"><Sidebar /></aside>
      <Sheet open={menu} onOpenChange={setMenu}>
        <SheetContent side="left" className="w-64 gap-0 p-0" showCloseButton={false}>
          <SheetTitle className="sr-only">Menu</SheetTitle>
          <Sidebar onNavigate={() => setMenu(false)} />
        </SheetContent>
      </Sheet>
      <header className="sticky top-0 z-30 flex flex-wrap items-center gap-3 border-b bg-card px-4 py-2.5 lg:px-6">
        <Button variant="outline" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setMenu(true)}><Menu /></Button>
        {migrations.length > 0 && selected && (
          <>
            <Picker label="Selected migration" className="w-56" value={String(selected.id)} onChange={(v) => select(Number(v))}
              options={migrations.map((m) => ({ value: String(m.id), label: `#${m.id} ${m.name}` }))} />
            <StatusPill status={selected.status} />
          </>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Label htmlFor="actor" className="hidden text-muted-foreground sm:block">Acting as</Label>
          <Input id="actor" key={actor} defaultValue={actor} maxLength={120} className="w-32 sm:w-40" onBlur={(e) => setActor(e.target.value)} />
          <NewMigration />
        </div>
      </header>
      <main key={pathname} className="mx-auto max-w-[1400px] px-4 py-6 lg:px-6">
        {error && (
          <Notice tone="bad">
            <div className="flex flex-wrap items-center justify-between gap-2">{error}<Button variant="outline" size="sm" onClick={refresh}>Try again</Button></div>
          </Notice>
        )}
        {ready ? <Outlet /> : <Loader2 className="mx-auto mt-20 animate-spin text-muted-foreground" aria-label="Loading" />}
      </main>
      <PlannerPopup />
    </div>
  )
}
