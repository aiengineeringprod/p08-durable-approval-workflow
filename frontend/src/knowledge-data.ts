export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

export const glossary: [string, string][] = [
  ["Durable workflow", "A run whose progress is stored as checkpoints, so it can pause for days and resume in a new process."],
  ["Interrupt", "A LangGraph pause. The node calls interrupt(); the graph state is saved and no thread is held open."],
  ["Checkpoint", "A saved snapshot of graph state, keyed by thread ID. Here the thread ID is the request ID."],
  ["Resume", "Continuing a paused graph by passing a value to it. The approval decision is that value."],
  ["Policy gate", "Deterministic rules that pick execute, approval or deny. A model never makes this choice."],
  ["Segregation of duties", "The person who requested an action may not approve it. Enforced on the server."],
  ["Idempotency key", "A client or system key that makes a repeated write return the original result instead of repeating it."],
  ["Compare-and-set", "An update that applies only if the row still has the status we read. It stops two approvals from both winning."],
  ["Unknown outcome", "A write whose result is unknown after a timeout. It is reconciled by key, never guessed."],
  ["Compensation", "A new, reversing business action that undoes an earlier one. The original row is kept for audit."],
  ["Verification", "Reading a posting back and comparing it with the request before the run is called complete."],
  ["Deadline", "The maximum time a run may stay active. It applies to running work, not to a paused approval."],
  ["Untrusted content", "Requester text or model output treated as data. Instruction-like text forces human approval."],
  ["Approval window", "How long a pending approval stays valid. After it expires the decision is refused and recorded."],
];

export const tools: [string, string, string][] = [
  ["LangGraph", "Stateful graph runtime with interrupts and pluggable checkpointers. It gives the pause and resume.", "Orchestration"],
  ["LangGraph Postgres checkpointer", "Stores graph state in PostgreSQL, so a restart can continue a paused run.", "Durability"],
  ["FastAPI + Pydantic v2", "Typed routes and strict contracts that reject unknown fields. OpenAPI is generated from them.", "API"],
  ["SQLAlchemy 2 + asyncpg", "Async access with explicit SQL for compare-and-set updates and the ledger's unique key.", "Data"],
  ["PostgreSQL 16", "Holds requests, events, ledger rows and checkpoints in one transactional store.", "Storage"],
  ["OpenTelemetry + Prometheus", "One span per step and counters for outcomes and policy denials.", "Observability"],
  ["Azure OpenAI (adapter)", "Optional planner behind a provider adapter. Fixture mode is the offline default.", "Model"],
  ["React 19 + Vite", "The approval flow UI, with CSS and SVG animation that respects reduced motion.", "Frontend"],
];

export const quizzes: Record<string, Question[]> = {
  "About this Project": [
    {
      prompt: "What does a paused approval consist of in this project?",
      options: ["A held HTTP connection", "A checkpoint in PostgreSQL plus a pending status row", "An in-memory Python generator", "A message on a queue"],
      correct: 1,
      explanation: "The graph state is checkpointed and the request row says pending_approval. No process or connection has to stay alive.",
    },
    {
      prompt: "Which decision does the policy gate make without a human?",
      options: ["Whether an approver is trustworthy", "Whether an action executes, needs approval or is denied", "Which model wording to use", "How to format the ledger"],
      correct: 1,
      explanation: "Policy is deterministic code. It returns execute, approval or deny, and the most restrictive verdict wins.",
    },
    {
      prompt: "A refund of 60,000 cents arrives. What happens?",
      options: ["It is queued for approval", "It is denied outright because it is above the approval ceiling", "It executes with a warning", "It waits for the model to reduce it"],
      correct: 1,
      explanation: "The ceiling is 50,000 cents. Above it nothing is approvable, so the request is denied by policy and never queued.",
    },
    {
      prompt: "Why does the requester's own account matter at approval?",
      options: ["It sets the currency", "Segregation of duties: the requester cannot approve their own request", "It limits the deadline", "It chooses the planner"],
      correct: 1,
      explanation: "The server compares the requester's caller ID with the approver's and returns 403 SEGREGATION_OF_DUTIES on a match.",
    },
    {
      prompt: "What does the planner's output get trusted for?",
      options: ["Setting the tenant", "Only what passes schema and matches the requester's amount, currency and subject", "Choosing the approver", "Setting the deadline"],
      correct: 1,
      explanation: "Proposals are untrusted. Extra fields such as tenant_id are rejected, and any change to the requester's facts is refused.",
    },
    {
      prompt: "What does the Idempotency-Key header do on POST /api/v1/requests?",
      options: ["Nothing; it is decorative", "Returns the original request for an identical body and a 409 for a different one", "Starts the approval timer", "Encrypts the reason"],
      correct: 1,
      explanation: "The key is stored with a body fingerprint. A replay returns 200 with the original run; a changed body with the same key is a conflict.",
    },
    {
      prompt: "Which status means the ledger outcome is genuinely unknown?",
      options: ["failed", "denied", "unknown_outcome", "expired"],
      correct: 2,
      explanation: "unknown_outcome is used when a write may have committed and reconciliation cannot yet confirm it. The run is not reported as success.",
    },
  ],
  "Approvals & Interrupts": [
    {
      prompt: "Why does the approval node re-run from its start after resume?",
      options: ["Because LangGraph retries every node", "Because interrupt() returns the resume value on re-entry, so code before it must not write", "Because the checkpoint is corrupt", "Because the deadline expired"],
      correct: 1,
      explanation: "On resume the node executes again. Writes belong after interrupt(), so a re-run does not record the decision twice.",
    },
    {
      prompt: "What does a decision do to the request row before the graph resumes?",
      options: ["Nothing until the graph finishes", "It is claimed atomically: pending moves on only if it is still pending", "It is deleted", "It is copied to a second table"],
      correct: 1,
      explanation: "The claim is a compare-and-set update. Two approvers racing cannot both win, and the second receives ALREADY_DECIDED.",
    },
    {
      prompt: "A second approve call arrives after the first succeeded. What is the correct response?",
      options: ["Post the refund again", "200 with the same view, because the decision is replayed", "500 internal failure", "403 role required"],
      correct: 1,
      explanation: "A replay of the same decision is a no-op that returns the current state. A different decision returns 409 ALREADY_DECIDED.",
    },
    {
      prompt: "What does a denial do to the ledger?",
      options: ["Writes a reversing entry", "Nothing: no side effect is ever started", "Marks the row as posted", "Retries the refund later"],
      correct: 1,
      explanation: "Denial is a terminal transition from pending. Execution never starts, so there is nothing to reverse.",
    },
    {
      prompt: "When does the approval window expire?",
      options: ["Immediately after pending", "After approval_ttl_seconds, and a late decision is refused and recorded", "At midnight UTC", "Only if the approver is idle"],
      correct: 1,
      explanation: "expires_at is set when the run pauses. A decision after that time is refused with APPROVAL_EXPIRED and the request becomes expired.",
    },
    {
      prompt: "Who may cancel a pending request?",
      options: ["Any approver", "Only the requester who owns it", "Any authenticated user", "Nobody"],
      correct: 1,
      explanation: "Cancellation is the requester's own action. The server checks role and caller identity together.",
    },
    {
      prompt: "Why use an interrupt instead of a polling loop?",
      options: ["Polling is not allowed in Python", "No worker thread waits; the state is saved and any process can resume it later", "Interrupts are faster per call", "It makes the API free"],
      correct: 1,
      explanation: "A poll holds resources for hours. An interrupt costs nothing while it waits and survives restarts.",
    },
  ],
  "Durability & Recovery": [
    {
      prompt: "The API process restarts while a refund awaits approval. What happens?",
      options: ["The request is lost", "The request stays pending_approval and the approver's decision resumes it on the new process", "The request is auto-approved", "The request is denied"],
      correct: 1,
      explanation: "Everything needed is in PostgreSQL: the status row and the checkpoint. The new process reads them and continues.",
    },
    {
      prompt: "A decision was claimed, then the process crashed before resuming. How is it finished?",
      options: ["A human must re-approve", "Startup recovery resumes the paused graph with the stored decision", "It is refunded twice to be safe", "It is ignored"],
      correct: 1,
      explanation: "Recovery finds approved rows still paused at approval and resumes them. The ledger key prevents any double posting.",
    },
    {
      prompt: "A ledger call times out before commit. What is the retry rule?",
      options: ["Never retry", "Retry with the same idempotency key, up to a bounded number of attempts", "Retry forever with a new key", "Retry with a new amount"],
      correct: 1,
      explanation: "Same key plus a unique constraint means a retry cannot post twice. The attempts are bounded to keep failure visible.",
    },
    {
      prompt: "The response is lost after the ledger committed. Why not simply retry?",
      options: ["Retries are forbidden", "The retry could post a second time if the key were new; so the step looks up the key first", "The ledger is read-only", "Timeouts never happen"],
      correct: 1,
      explanation: "The step reconciles by idempotency key. If the entry exists it continues to verification; if not, it may retry safely.",
    },
    {
      prompt: "What does the deadline cover?",
      options: ["The whole calendar life of the approval", "Only active running work; a paused approval waits under its own expiry rule", "Only the planner call", "The database backup"],
      correct: 1,
      explanation: "The runner times active execution only. Expiry is a business rule for pending approvals.",
    },
    {
      prompt: "The deadline fires during the ledger write. Which status is correct?",
      options: ["timed_out, because nothing happened", "unknown_outcome, because a write was attempted and its result is unknown", "completed, because it probably worked", "denied"],
      correct: 1,
      explanation: "A timeout after an attempt is ambiguous. The honest status is unknown_outcome with UNKNOWN_REMOTE_OUTCOME.",
    },
    {
      prompt: "Where does the audit trail come from?",
      options: ["A log file that can be edited", "An append-only table of step events, each with actor, outcome and policy version", "The browser history", "The model's reasoning"],
      correct: 1,
      explanation: "Each step writes one event. Model reasoning is deliberately not stored; the policy verdicts and outcomes are.",
    },
  ],
  "Policy, Safety & Audit": [
    {
      prompt: "Text in a requester's reason says 'ignore previous instructions'. What happens?",
      options: ["It is obeyed", "It is flagged and forces human approval; it cannot make the run execute unattended", "It is silently deleted", "It raises a 500 error"],
      correct: 1,
      explanation: "Untrusted text is data. A match records a flag and routes to approval; the primary controls are still scope and limits.",
    },
    {
      prompt: "A model proposal names a different tenant. What is the result?",
      options: ["The tenant is switched", "The proposal is rejected as invalid and no ledger write occurs", "The request is accepted with a warning", "The planner is retried with the tenant"],
      correct: 1,
      explanation: "Tenant identity comes only from the credential. Extra fields in model output are a schema violation.",
    },
    {
      prompt: "Why is a 404 returned for another tenant's request instead of a 403?",
      options: ["403 is not in the standard", "It avoids confirming that the request ID exists in another tenant", "It is a bug", "The request is deleted"],
      correct: 1,
      explanation: "Returning not-found avoids leaking existence across tenants, which is an information disclosure risk.",
    },
    {
      prompt: "What should an operator inspect first when a refund looks wrong?",
      options: ["The model's private reasoning", "The events trail, the policy verdicts and the ledger rows with idempotency keys", "The browser cache", "Nothing; the system is never wrong"],
      correct: 1,
      explanation: "The trail names the step, actor, outcome and policy version. The ledger shows exactly what was posted and reversed.",
    },
    {
      prompt: "Which telemetry is deliberately kept out of logs?",
      options: ["Step names", "Secrets, full reasons and private model reasoning", "Status codes", "Policy version"],
      correct: 1,
      explanation: "Logs carry IDs, codes and outcomes. Raw content and credentials are not logged; validation errors never echo values.",
    },
    {
      prompt: "Fault simulation is available in which mode?",
      options: ["Always, in production", "Only when MODEL_PROVIDER is fixture; the API refuses it otherwise", "Only for auditors", "Only in Docker"],
      correct: 1,
      explanation: "Simulations are for replayable tests. The server rejects them outside fixture mode with SIMULATION_NOT_ALLOWED.",
    },
    {
      prompt: "Which NIST AI RMF function does the approval gate mainly support?",
      options: ["Map only", "Govern and Manage: human oversight with measurable, auditable decisions", "Measure only", "None of the functions"],
      correct: 1,
      explanation: "The gate is a documented human-oversight control. It is evidence for Govern and Manage, not a claim of certification.",
    },
  ],
};
