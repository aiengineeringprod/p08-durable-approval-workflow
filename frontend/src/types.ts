export type Role = "requester" | "approver" | "auditor";
export type Currency = "USD" | "EUR" | "GBP";
export type Simulation = "none" | "transient_timeout" | "unknown_outcome" | "verify_mismatch";

export type WorkflowStatus =
  | "running"
  | "pending_approval"
  | "completed"
  | "denied"
  | "cancelled"
  | "expired"
  | "compensated"
  | "failed"
  | "timed_out"
  | "unknown_outcome";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  provider: "fixture" | "azure";
  planner: string;
  policy_version: string;
}

export interface RequestView {
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  action_type: string;
  subject_ref: string;
  amount_cents: number;
  currency: Currency;
  status: WorkflowStatus;
  route: "execute" | "approval" | "deny" | null;
  decision: "approve" | "deny" | "cancel" | "expire" | null;
  approver_id: string | null;
  error_code: string | null;
  ledger_entry_id: string | null;
  compensated: boolean;
  flags: string[];
  deadline_seconds: number;
  expires_at: string | null;
  decided_at: string | null;
  trace_id: string;
  request_id: string | null;
  created_at: string;
  updated_at: string;
  evidence_reference: string;
}

export interface EventView {
  id: number;
  step: string;
  action: string;
  actor: string;
  outcome: string;
  policy_version: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface Checkpoint {
  thread_id: string;
  paused: boolean;
  next_nodes: string[];
  interrupt: { awaiting?: string; amount_cents?: number; policy_codes?: string[] } | null;
}

export interface LedgerEntry {
  id: string;
  request_id: string;
  kind: "post" | "reverse";
  amount_cents: number;
  currency: Currency;
  subject_ref: string;
  idempotency_key: string;
  reverses_id: string | null;
  created_at: string;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
