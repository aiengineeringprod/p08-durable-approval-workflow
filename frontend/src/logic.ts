import type { Role, RequestView, WorkflowStatus } from "./types";

export const FLOW_LABELS = ["Request", "Pending approval", "Approve or deny", "Resume", "Settle"] as const;
export const TERMINAL: WorkflowStatus[] = [
  "completed", "denied", "cancelled", "expired", "compensated", "failed", "timed_out", "unknown_outcome",
];
export const AMOUNT_AUTO_LIMIT_CENTS = 5000;
export const AMOUNT_CEILING_CENTS = 50000;

export type FlowState = "done" | "active" | "pending" | "skipped" | "blocked";
export interface FlowStep { label: string; state: FlowState }

export const isTerminal = (status: WorkflowStatus) => TERMINAL.includes(status);

export const formatStatus = (status: string) => status.replaceAll("_", " ");

export const formatMoney = (cents: number, currency: string) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency }).format(cents / 100);

/**
 * Five-step animated flow derived from the persisted request. Pure, so the UI shows exactly what
 * the database and checkpoint say and nothing the client invented.
 */
export function flowSteps(view: Pick<RequestView, "status" | "route" | "decision"> | null): FlowStep[] {
  const labels = FLOW_LABELS.map((label) => ({ label, state: "pending" as FlowState }));
  if (!view) return labels;
  const [request, pending, decide, resume, settle] = labels;
  request.state = "done";
  const terminal = isTerminal(view.status);

  if (view.route !== "approval") {
    pending.state = "skipped";
    decide.state = "skipped";
    resume.state = terminal ? "done" : "active";
    settle.state = terminal ? "active" : "pending";
    if (terminal) resume.state = "done";
    return labels;
  }

  if (view.status === "pending_approval") {
    pending.state = "active";
    return labels;
  }
  pending.state = "done";
  if (view.decision === "approve") {
    decide.state = "done";
    resume.state = terminal ? "done" : "active";
    settle.state = terminal ? "active" : "pending";
    return labels;
  }
  if (view.decision) {
    decide.state = "blocked";
    resume.state = "skipped";
    settle.state = "active";
    return labels;
  }
  // Policy routed to approval but the decision was never recorded (for example an expiry).
  decide.state = terminal ? "blocked" : "active";
  settle.state = terminal ? "active" : "pending";
  return labels;
}

/** Index of the step to highlight with the moving marker. */
export function activeStepIndex(steps: FlowStep[]): number {
  const index = steps.findIndex((step) => step.state === "active");
  return index >= 0 ? index : steps.length - 1;
}

/** Separation of duties in the UI mirrors the server rule. The server still enforces it. */
export function canDecide(role: Role | undefined, callerId: string | undefined, requesterCallerId: string) {
  return role === "approver" && callerId !== undefined && callerId !== requesterCallerId;
}

export function canCancel(role: Role | undefined, callerId: string | undefined, requesterCallerId: string) {
  return role === "requester" && callerId === requesterCallerId;
}

export function routeFor(amountCents: number): "execute" | "approval" | "deny" {
  if (amountCents > AMOUNT_CEILING_CENTS) return "deny";
  return amountCents > AMOUNT_AUTO_LIMIT_CENTS ? "approval" : "execute";
}

export function describeOutcome(view: RequestView): string {
  switch (view.status) {
    case "pending_approval":
      return "Paused at a durable interrupt. The graph state is in PostgreSQL and waits for a named approver.";
    case "completed":
      return view.route === "approval"
        ? "Approved, resumed from the checkpoint, posted once and verified by read-back."
        : "Within the auto limit: posted once and verified by read-back. No human was needed.";
    case "denied":
      return view.error_code === "AMOUNT_ABOVE_CEILING"
        ? "Policy denied it outright. Amounts above the ceiling are never queued."
        : "Denied by an approver. No ledger write occurred.";
    case "cancelled":
      return "Withdrawn by the requester while pending. No ledger write occurred.";
    case "expired":
      return "The approval window elapsed before a decision. Nothing was posted.";
    case "compensated":
      return "Verification failed, so a reversing ledger entry was written. Both rows are kept.";
    case "unknown_outcome":
      return "The ledger outcome is unknown. Nothing is retried blindly; reconcile by idempotency key.";
    case "timed_out":
      return "The deadline passed before any side effect. Nothing was posted.";
    case "failed":
      return `Failed${view.error_code ? `: ${view.error_code}` : ""}. Nothing was left posted.`;
    default:
      return "Running. Stage events appear as each step finishes.";
  }
}

export function validateRequest(input: { amountCents: number; reason: string; purpose: string; subjectRef: string }): string | null {
  if (!Number.isInteger(input.amountCents) || input.amountCents < 1) return "Enter a whole amount of at least 0.01.";
  if (input.amountCents > 100_000_000) return "Amount must be 1,000,000.00 or less.";
  if (input.reason.trim().length < 5) return "Give a reason of at least 5 characters.";
  if (input.reason.length > 300) return "Reason must be 300 characters or fewer.";
  if (input.purpose.trim().length < 5) return "Purpose must be at least 5 characters.";
  if (!/^[A-Za-z0-9_-]{3,40}$/.test(input.subjectRef)) return "Account reference: 3 to 40 letters, digits, - or _.";
  return null;
}
