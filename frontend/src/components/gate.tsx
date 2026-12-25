import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { MigrationDetail, PlanVersion } from '@/lib/api'
import { useStore } from '@/lib/store'
import { NewMigration } from './shell'

export function WithMigration({ children }: { children: (m: MigrationDetail) => ReactNode }) {
  const { selected, error } = useStore()
  if (error && !selected) return null
  if (!selected) {
    return (
      <div className="rounded-xl border border-dashed bg-card p-10 text-center">
        <p className="mb-4 text-sm text-muted-foreground">There are no migrations yet. Create one to start mapping.</p>
        <NewMigration />
      </div>
    )
  }
  return <div key={selected.id}>{children(selected)}</div>
}

export function WithPlan({ children }: { children: (m: MigrationDetail, plan: PlanVersion) => ReactNode }) {
  return (
    <WithMigration>
      {(m) => m.plan ? children(m, m.plan) : (
        <div className="rounded-xl border border-dashed bg-card p-10 text-center text-sm text-muted-foreground">
          This migration has no plan yet. <Link className="font-medium text-primary underline" to="/mapping">Generate one in the mapping workbench</Link>.
        </div>
      )}
    </WithMigration>
  )
}
