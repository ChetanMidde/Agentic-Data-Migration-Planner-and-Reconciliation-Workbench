export type Issue = { level: 'error' | 'warning'; code: string; target_field: string | null; message: string }
export type Transformation = {
  type: string
  part?: 'first' | 'last'
  value?: string | number
  input_format?: string
  output_format?: string
}
export type Mapping = {
  target_field: string
  source_field: string | null
  transformations: Transformation[]
  confidence: number | null
  rationale: string
}
export type Severity = 'low' | 'medium' | 'high'
export type PlanContent = {
  summary: string
  mappings: Mapping[]
  risks: { severity: Severity; target_field: string | null; message: string }[]
  clarification_questions: { question: string; target_field: string | null }[]
}
export type Approval = { decision: 'approved' | 'rejected'; reviewer: string; comment: string; decided_at: string; plan_hash: string }
export type PlanVersion = {
  id: number
  version: number
  content: PlanContent
  content_hash: string
  origin: 'openai' | 'gemini' | 'rules' | 'user'
  model: string | null
  change_note: string
  created_by: string
  created_at: string
  is_current: boolean
  status: 'pending' | 'approved' | 'rejected' | 'superseded'
  approval: Approval | null
  issues?: Issue[]
}
export type MigrationStatus =
  | 'draft' | 'pending_approval' | 'approved' | 'rejected' | 'running' | 'partial' | 'completed' | 'rolled_back'
export type Migration = {
  id: number
  name: string
  source_name: string
  status: MigrationStatus
  created_by: string
  created_at: string
  updated_at: string
  current_version: number | null
  inserted: number
  quarantined: number
  duplicates: number
  attempts: number
  reconciliation: 'matched' | 'mismatched' | null
}
export type Answer = { question: string; answer: string; answered_by: string; answered_at: string }
export type MigrationDetail = Migration & { source_count: number; source_fields: Field[]; plan: PlanVersion | null; answers: Answer[] }
export type Field = {
  name: string
  type: string
  description: string
  required?: boolean
  unique?: boolean
  min?: number
  max?: number
  max_length?: number
  format?: string
  enum?: string[]
}
export type Schema = { name: string; description: string; fields: Field[]; record_count: number }
export type SourceItem = { id: number | null; name: string; created_at: string | null; record_count: number; is_sample: boolean; is_active: boolean }
export type CatalogItem = { type: string; label: string; description: string; params: Record<string, unknown> }
export type Schemas = { source: Schema; target: Schema; transformations: CatalogItem[] }
export type Row = Record<string, string | number | null>
export type FieldError = {
  target_field: string
  source_field: string | null
  code: string
  message: string
  source_value: string | number | null
  transformed_value: string | number | null
  failed_step: string | null
}
export type RecordResult = {
  source_record_id: string
  accepted: boolean
  is_duplicate: boolean
  source: Row
  target: Row
  errors: FieldError[]
}
export type DryRun = {
  id: number
  created_at: string
  records: RecordResult[]
  summary: {
    source_count: number
    accepted: number
    rejected: number
    duplicates: number
    errors_by_code: Record<string, number>
    errors_by_field: Record<string, number>
    plan_version: number
    target_checksum_before: string
    target_checksum_after: string
    target_unchanged: boolean
  }
}
export type Run = {
  id: number
  migration_id: number
  migration_name?: string
  plan_version: number
  attempt: number
  status: 'running' | 'completed' | 'failed' | 'interrupted'
  total: number
  inserted: number
  quarantined: number
  skipped: number
  batches_committed: number
  error: string | null
  triggered_by: string
  started_at: string
  finished_at: string | null
}
export type QuarantineRow = {
  id: number
  source_record_id: string
  is_duplicate: 0 | 1
  source: Row
  errors: FieldError[]
  quarantined_at: string
}
export type Check = { name: string; expected: number; actual: number; passed: boolean; explanation: string }
export type Reconciliation = {
  id: number
  status: 'matched' | 'mismatched'
  created_at: string
  report: {
    source_count: number
    accepted: number
    rejected: number
    inserted: number
    quarantined: number
    duplicates: number
    matched_records: number
    attempt: number
    checks: Check[]
    missing: { source_record_id: string; customer_id: number; reason: string }[]
    unexpected: { source_record_id: string; customer_id: number; reason: string }[]
    mismatched: {
      source_record_id: string
      customer_id: number
      expected_hash: string
      actual_hash: string
      fields: { field: string; expected: string | number | null; actual: string | number | null }[]
    }[]
  }
}
export type AgentRun = {
  id: number
  plan_version: number | null
  planner: Planner
  model: string | null
  status: 'succeeded' | 'failed'
  error: string | null
  started_at: string
  finished_at: string
  steps: { tool: string; args: unknown; ok: boolean; result: unknown }[]
}
export type AuditEvent = {
  id: number
  migration_id: number | null
  migration_name: string | null
  event_type: string
  actor: string
  detail: Record<string, unknown>
  created_at: string
}
export type HistoryData = {
  events: AuditEvent[]
  runs: Run[]
  approvals: {
    id: number
    migration_name: string
    plan_version: number
    plan_hash: string
    decision: 'approved' | 'rejected'
    reviewer: string
    comment: string
    decided_at: string
  }[]
  rollbacks: {
    id: number
    migration_name: string
    rows_deleted: number
    rows_already_absent: number
    checksum_before: string
    checksum_after: string
    original_checksum: string
    reason: string
    performed_by: string
    performed_at: string
  }[]
}
export type DashboardData = {
  source_records: number
  target_records: number
  awaiting_approval: number
  open_quarantine: number
  migrations: Migration[]
  errors_by_code: Record<string, number>
  recent_events: AuditEvent[]
}
export type Profile = {
  field: string
  total: number
  blank: number
  distinct: number
  padded_whitespace: number
  integer_like: number
  date_format_matches: Record<string, number>
  examples: (string | number)[]
}
export type Planner = 'openai' | 'gemini' | 'rules'
export type Config = { openai_configured: boolean; openai_model: string; gemini_configured: boolean; gemini_model: string; batch_size: number; max_source_records: number }

export class ApiError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, body === undefined ? undefined : {
      method: 'POST',
      headers: { 'Content-Type': body instanceof File ? 'text/csv' : 'application/json' },
      body: body instanceof File ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('offline', 'Cannot reach the server. Check that the backend is running.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(data?.code ?? 'error', data?.message ?? `The server is unavailable (HTTP ${response.status}). Check that the backend is running.`)
  }
  return data as T
}
