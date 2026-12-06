import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, CheckCircle2, ChevronRight, CircleHelp, Code2, ExternalLink, FileText,
  Layers, ListChecks, LogOut, Send, ShieldCheck, Workflow, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Flow from "./Flow";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import {
  canCancel, canDecide, describeOutcome, formatMoney, formatStatus, isTerminal, routeFor, validateRequest,
} from "./logic";
import type {
  ApiOperation, Checkpoint, Currency, EventView, LedgerEntry, RequestView, Role, Session, Simulation,
} from "./types";

const KNOWLEDGE_PAGES: { label: string; icon: LucideIcon }[] = [
  { label: "About this Project", icon: FileText },
  { label: "From the Book", icon: BookOpen },
  { label: "Code Explained", icon: Code2 },
  { label: "Tools & Frameworks", icon: Layers },
  { label: "Term Glossary", icon: BookOpen },
  { label: "API Explorer", icon: Braces },
];
const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);
const ACTIVE = ["running", "pending_approval"];

function Badge({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{formatStatus(status)}</span>;
}

export default function App() {
  const [page, setPage] = useState("Workflow Lab");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requests, setRequests] = useState<RequestView[]>([]);
  const [queue, setQueue] = useState<RequestView[]>([]);
  const [ledger, setLedger] = useState<LedgerEntry[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [events, setEvents] = useState<EventView[]>([]);
  const [checkpoint, setCheckpoint] = useState<Checkpoint | null>(null);
  const [amount, setAmount] = useState("12.50");
  const [currency, setCurrency] = useState<Currency>("USD");
  const [subject, setSubject] = useState("acct-1042");
  const [purpose, setPurpose] = useState("Refund a duplicate card charge");
  const [reason, setReason] = useState("Customer was charged twice for invoice 778.");
  const [simulation, setSimulation] = useState<Simulation>("none");
  const [decisionReason, setDecisionReason] = useState("Reviewed against the ledger.");
  const [module, setModule] = useState("graph");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    return data as T;
  }, [key]);

  const selected = requests.find((row) => row.id === selectedId) ?? requests[0] ?? null;
  const requesterCaller = selected?.caller_id ?? "";
  const role = session?.role;
  const pendingCount = requests.filter((row) => row.status === "pending_approval").length;
  const postings = ledger.filter((row) => row.kind === "post").length;

  // Poll the authoritative server state. The UI never invents a status.
  useEffect(() => {
    if (!session) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      let active = false;
      try {
        const rows = await api<RequestView[]>("/api/v1/requests");
        if (!disposed) { setRequests(rows); active = rows.some((row) => ACTIVE.includes(row.status)); }
        if (session.role === "approver") {
          const pending = await api<RequestView[]>("/api/v1/approvals");
          if (!disposed) setQueue(pending);
        }
        const entries = await api<LedgerEntry[]>("/api/v1/ledger/entries");
        if (!disposed) setLedger(entries);
        const focus = rows.find((row) => row.id === selectedId) ?? rows[0];
        if (focus && !disposed) {
          const [trail, state] = await Promise.all([
            api<EventView[]>(`/api/v1/requests/${focus.id}/events`),
            api<Checkpoint>(`/api/v1/requests/${focus.id}/checkpoint`),
          ]);
          if (!disposed) { setEvents(trail); setCheckpoint(state); }
        }
      } catch (failure) {
        if (!disposed) setError(message(failure, "Refresh failed"));
      }
      if (!disposed) timer = setTimeout(() => { void tick(); }, active ? 900 : 4000);
    };
    void tick();
    return () => { disposed = true; clearTimeout(timer); };
  }, [api, session, selectedId]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => {
      if (!disposed) setSource(result.source);
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "Source loading failed")); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    fetch("/openapi.json").then((response) => response.json()).then((schema: { paths: Record<string, Record<string, { summary?: string }>> }) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post", "delete"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "OpenAPI loading failed")); });
    return () => { disposed = true; };
  }, [page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result);
      setPage(result.role === "approver" ? "Approval Queue" : "Workflow Lab");
    } catch (failure) { setError(message(failure, "Connection failed")); }
    finally { setBusy(false); }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!session) return;
    const amountCents = Math.round(Number(amount) * 100);
    const problem = validateRequest({ amountCents, reason, purpose, subjectRef: subject });
    if (problem) { setError(problem); return; }
    setBusy(true); setError("");
    try {
      const view = await api<RequestView>("/api/v1/requests", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose,
          action_type: "issue_refund", subject_ref: subject, amount_cents: amountCents,
          currency, reason, deadline_seconds: 10, simulation,
        }),
      });
      setSelectedId(view.id);
      setRequests((previous) => [view, ...previous.filter((row) => row.id !== view.id)]);
    } catch (failure) { setError(message(failure, "Submission failed")); }
    finally { setBusy(false); }
  };

  const decide = async (id: string, action: "approve" | "deny" | "cancel") => {
    setBusy(true); setError("");
    try {
      const view = await api<RequestView>(`/api/v1/requests/${id}/${action}`, {
        method: "POST", body: JSON.stringify({ reason: decisionReason }),
      });
      setRequests((previous) => previous.map((row) => (row.id === view.id ? view : row)));
      setSelectedId(view.id);
    } catch (failure) { setError(message(failure, "Decision failed")); }
    finally { setBusy(false); }
  };

  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;
  const lab = selected ? (
    <DecisionPanel
      view={selected} role={role} callerId={session?.caller_id} busy={busy}
      reason={decisionReason} setReason={setDecisionReason}
      onDecide={(action) => { void decide(selected.id, action); }}
      requesterCaller={requesterCaller}
    />
  ) : null;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Workflow size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">08</span><div>Durable Approval<small>Volume 05 / Project 08</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Workflow Lab", Send)}
        {nav("Approval Queue", ListChecks)}
        {nav("Audit Trail", Activity)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map(({ label, icon }) => nav(label, icon, true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setRequests([]); setQueue([]); setLedger([]); setSelectedId("");
            setEvents([]); setCheckpoint(null);
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P08</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Deny by default</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use a requester, approver or auditor key from your local .env. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Workflow Lab" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 08 / ORCHESTRATION</span><h1>Pause for approval. Resume without losing state.</h1>
            <p>Start a refund. Policy decides whether it runs, waits for a named approver, or is denied. Approval is a checkpoint, so it survives a restart.</p></div>
            <span className="chapter-tag"><Workflow size={14} /> LangGraph</span></div>
          <div className="stat-grid">
            {[["REQUESTS", String(requests.length).padStart(2, "0"), "In this tenant", FileText],
              ["PENDING", String(pendingCount).padStart(2, "0"), "Waiting at an interrupt", ListChecks],
              ["POSTINGS", String(postings).padStart(2, "0"), "Ledger writes committed", CheckCircle2],
              ["POLICY", session?.policy_version.split("-").slice(-1)[0] ?? "-", session?.provider === "azure" ? "Azure planner" : "Fixture planner, offline", ShieldCheck]].map(([label, value, caption, Icon]) => {
              const MetricIcon = Icon as LucideIcon;
              return <article className="stat-card" key={String(label)}><span>{String(label)}<MetricIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
            })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / START A REFUND</span><h2>New request</h2></div><Send size={20} className="teal" /></div>
              {role !== "requester" && session && <div className="notice">Your role ({role}) cannot start requests. Use a requester key. You can still decide pending items.</div>}
              <form onSubmit={(event) => { void submit(event); }} className="ingest-form">
                <div className="form-grid">
                  <label>Amount<input aria-label="Amount" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
                  <label>Currency<select aria-label="Currency" value={currency} onChange={(event) => setCurrency(event.target.value as Currency)}>
                    {(["USD", "EUR", "GBP"] as Currency[]).map((value) => <option key={value} value={value}>{value}</option>)}</select></label>
                </div>
                <label>Account reference<input aria-label="Account reference" value={subject} maxLength={40} onChange={(event) => setSubject(event.target.value)} /></label>
                <label>Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
                <label>Reason<textarea aria-label="Reason" rows={3} maxLength={300} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
                {session?.provider === "fixture" && <label>Fault simulation (fixture only)<select aria-label="Fault simulation" value={simulation} onChange={(event) => setSimulation(event.target.value as Simulation)}>
                  <option value="none">none</option><option value="transient_timeout">transient timeout, retried</option>
                  <option value="unknown_outcome">lost response, reconciled</option><option value="verify_mismatch">verification mismatch, compensated</option>
                </select></label>}
                <p className="route-hint" aria-live="polite">Policy preview: <strong>{routeFor(Math.round(Number(amount) * 100) || 0)}</strong> (the server makes the final decision)</p>
                <button className="primary" disabled={!session || busy || role !== "requester"}><Send size={14} /> {busy ? "Submitting..." : "Start workflow"}</button>
              </form>
              <div className="boundary-note"><ShieldCheck size={15} /><p>Requester text is untrusted. Instruction-like text forces human approval. The requester can never approve their own request.</p></div>
            </article>
            <article className="card evidence-panel">
              <div className="card-heading"><div><span className="eyebrow">LIVE FLOW</span><h2>{selected ? `${selected.purpose}` : "No request selected"}</h2></div>
                {selected ? <Badge status={selected.status} /> : <span className="tag">Idle</span>}</div>
              <Flow view={selected} />
              {selected && <>
                <p className="outcome-line" role="status">{describeOutcome(selected)}</p>
                <div className="mini-metrics">
                  <div><strong>{formatMoney(selected.amount_cents, selected.currency)}</strong><span>amount</span></div>
                  <div><strong>{selected.route ?? "pending"}</strong><span>policy route</span></div>
                  <div><strong>{checkpoint?.paused ? `at ${checkpoint.next_nodes[0]}` : isTerminal(selected.status) ? "finished" : "running"}</strong><span>checkpoint</span></div>
                </div>
                {selected.flags.length > 0 && <p className="flag-line">Flags: {selected.flags.join(", ")}</p>}
                <p className="muted small">Evidence: {selected.evidence_reference} / trace {selected.trace_id.slice(0, 12)}</p>
                {lab}
              </>}
            </article>
          </div>
          <div className="section-subheading"><div><span className="eyebrow">RECENT REQUESTS</span><h2>Workflow runs</h2></div></div>
          <div className="card history-table">{requests.length === 0 ? <div className="empty"><Activity /><h3>No requests yet</h3><p>Start a refund to watch the flow.</p></div> :
            <table><thead><tr><th>Purpose</th><th>Amount</th><th>Status</th><th>Created</th></tr></thead><tbody>
              {requests.map((row) => <tr key={row.id} className={row.id === selected?.id ? "selected-row" : ""}>
                <td><button className="text-button" onClick={() => setSelectedId(row.id)}>{row.purpose}</button><small>{row.id.slice(0, 8)}</small></td>
                <td>{formatMoney(row.amount_cents, row.currency)}</td>
                <td><Badge status={row.status} /></td>
                <td>{new Date(row.created_at).toLocaleTimeString()}</td>
              </tr>)}</tbody></table>}</div>
        </section>}

        {page === "Approval Queue" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">PENDING / DURABLE / SEGREGATED</span><h1>Approval Queue</h1>
            <p>Requests paused at an interrupt. Approve or deny with a reason. Requesters cannot decide their own items; the server enforces this too.</p></div>
          {queue.length === 0 ? <div className="empty card"><ListChecks /><h3>Nothing waiting</h3><p>{role === "approver" ? "New refunds above the auto limit will appear here." : "Connect with an approver key to see the queue."}</p></div> :
            <div className="hit-list">{queue.map((item) => <article className="card hit-card" key={item.id}>
              <div className="card-heading"><div><span className="eyebrow">PAUSED AT approval</span><h2>{formatMoney(item.amount_cents, item.currency)} / {item.subject_ref}</h2></div><Badge status={item.status} /></div>
              <p>{item.purpose}</p>
              <p className="muted small">Requested by {item.caller_id}. Expires {item.expires_at ? new Date(item.expires_at).toLocaleString() : "never"}.</p>
              {item.flags.length > 0 && <p className="flag-line">Untrusted-content flags: {item.flags.join(", ")}</p>}
              <DecisionPanel view={item} role={role} callerId={session?.caller_id} busy={busy}
                reason={decisionReason} setReason={setDecisionReason} requesterCaller={item.caller_id}
                onDecide={(action) => { void decide(item.id, action); }} />
            </article>)}</div>}
        </section>}

        {page === "Audit Trail" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">APPEND-ONLY / POLICY-VERSIONED</span><h1>Audit Trail</h1>
            <p>Every step writes one event with actor, outcome and policy version. Ledger rows show what was posted and reversed.</p></div>
          <div className="history-layout">
            <article className="card history-table">
              <div className="card-heading"><div><span className="eyebrow">EVENTS</span><h2>{selected ? selected.purpose : "No request selected"}</h2></div></div>
              {events.length === 0 ? <div className="empty"><Activity /><h3>No events</h3><p>Start or select a request.</p></div> :
                <table><thead><tr><th>Step</th><th>Action</th><th>Actor</th><th>Outcome</th></tr></thead><tbody>
                  {events.map((event) => <tr key={event.id}><td>{event.step}</td><td><code>{event.action}</code></td><td>{event.actor}</td><td>{event.outcome}</td></tr>)}
                </tbody></table>}
            </article>
            <article className="card evidence-panel">
              <div className="card-heading"><div><span className="eyebrow">LEDGER</span><h2>Postings and reversals</h2></div></div>
              {ledger.length === 0 ? <p className="muted">No ledger rows in this tenant yet.</p> :
                <ul className="chunk-list">{ledger.map((row) => <li key={row.id}>
                  <span className="chunk-index">{row.kind === "post" ? "+" : "-"}</span>
                  <div><small>{row.kind} / {formatMoney(row.amount_cents, row.currency)} / {row.idempotency_key}</small><p>{row.reverses_id ? `reverses ${row.reverses_id.slice(0, 8)}` : row.subject_ref}</p></div>
                </li>)}</ul>}
            </article>
          </div>
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. Decisions require the approver role; creation requires the requester role.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples"><article className="card"><h2>Start a refund</h2><pre>{JSON.stringify({
            tenant_id: session?.tenant_id || "learning-lab", caller_id: session?.caller_id || "requester-1",
            purpose: "Refund a duplicate card charge", action_type: "issue_refund", subject_ref: "acct-1042",
            amount_cents: 20000, currency: "USD", reason: "Customer was charged twice for invoice 778.",
          }, null, 2)}</pre></article><article className="card"><h2>Actionable failure codes</h2>
            <p><b>401</b> AUTHENTICATION_REQUIRED</p><p><b>403</b> ROLE_REQUIRED / SEGREGATION_OF_DUTIES / IDENTITY_MISMATCH</p>
            <p><b>404</b> REQUEST_NOT_FOUND / MODULE_NOT_ALLOWED</p><p><b>409</b> ALREADY_DECIDED / APPROVAL_EXPIRED / IDEMPOTENCY_CONFLICT / STATE_CONFLICT</p>
            <p><b>422</b> VALIDATION_FAILED / SIMULATION_NOT_ALLOWED</p><p><b>503</b> DATABASE_UNAVAILABLE</p>
            <p>Run statuses: unknown_outcome means reconcile by key, not retry.</p></article></div>
        </section>}

        {KNOWLEDGE_PAGES.some(({ label }) => label === page) && page !== "API Explorer" && <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P08 / Durable Approval Workflow</span><span>Learning project. Fixture planner by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}

function DecisionPanel({ view, role, callerId, busy, reason, setReason, onDecide, requesterCaller }: {
  view: RequestView; role: Role | undefined; callerId: string | undefined; busy: boolean;
  reason: string; setReason: (value: string) => void; requesterCaller: string;
  onDecide: (action: "approve" | "deny" | "cancel") => void;
}) {
  if (view.status !== "pending_approval") return null;
  const approver = canDecide(role, callerId, requesterCaller);
  const requester = canCancel(role, callerId, requesterCaller);
  return <div className="decision-panel">
    <label>Decision reason<input aria-label="Decision reason" minLength={5} maxLength={300} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
    <div className="decision-actions">
      {approver && <>
        <button className="primary" disabled={busy || reason.trim().length < 5} onClick={() => onDecide("approve")}><CheckCircle2 size={14} /> Approve</button>
        <button className="danger" disabled={busy || reason.trim().length < 5} onClick={() => onDecide("deny")}><X size={14} /> Deny</button>
      </>}
      {requester && <button className="secondary" disabled={busy} onClick={() => onDecide("cancel")}>Withdraw request</button>}
      {!approver && !requester && <p className="muted small">Only an approver other than the requester can decide this item.</p>}
    </div>
  </div>;
}
