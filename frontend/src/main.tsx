import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Shell } from '@/components/shell'
import { Toaster } from '@/components/ui/sonner'
import { PlanningProvider } from '@/lib/planning'
import { StoreProvider } from '@/lib/store'
import Approvals from '@/pages/approvals'
import Dashboard from '@/pages/dashboard'
import DryRunPage from '@/pages/dry-run'
import Execution from '@/pages/execution'
import HistoryPage from '@/pages/history'
import MappingPage from '@/pages/mapping'
import Plans from '@/pages/plans'
import Quarantine from '@/pages/quarantine'
import ReconciliationPage from '@/pages/reconciliation'
import SchemasPage from '@/pages/schemas'
import './index.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <StoreProvider><PlanningProvider>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Dashboard />} />
            <Route path="schemas" element={<SchemasPage />} />
            <Route path="mapping" element={<MappingPage />} />
            <Route path="plans" element={<Plans />} />
            <Route path="approvals" element={<Approvals />} />
            <Route path="dry-run" element={<DryRunPage />} />
            <Route path="execution" element={<Execution />} />
            <Route path="reconciliation" element={<ReconciliationPage />} />
            <Route path="quarantine" element={<Quarantine />} />
            <Route path="history" element={<HistoryPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
        <Toaster theme="light" position="bottom-center" duration={3000} />
      </PlanningProvider></StoreProvider>
    </BrowserRouter>
  </StrictMode>,
)
