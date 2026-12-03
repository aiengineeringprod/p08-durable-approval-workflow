import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["graph", "LangGraph topology and the approval interrupt edge"],
  ["runner", "Deadlines, unknown-outcome classification and crash recovery"],
  ["service", "Business rules: create, decide, idempotency and segregation"],
  ["state-machine", "Legal status transitions"],
  ["intake", "Step 1: accept and record the request"],
  ["propose", "Step 2: validate untrusted model output"],
  ["policy-gate", "Step 3: deterministic policy routing"],
  ["approval", "Step 4: the human interrupt and resume"],
  ["execute", "Step 5: idempotent ledger write with bounded retries"],
  ["verify", "Step 6: read-back verification"],
  ["compensate", "Step 7: reversing entry on mismatch"],
  ["policies", "Policy version and verdict aggregation"],
  ["store", "Compare-and-set status writes and the audit log"],
  ["ledger", "Refund ledger with unique idempotency keys"],
  ["api", "HTTP routes, roles and error envelopes"],
];

/** Inline SVG: the three outcomes of policy, with the amount thresholds. */
export function PolicyInfographic() {
  const lanes = [
    ["Up to $50.00", "Execute", "Verified automatically", "execute"],
    ["$50.01 to $500.00", "Approval", "Pauses for a named approver", "approval"],
    ["Above $500.00", "Deny", "Refused by policy, never queued", "deny"],
  ];
  return (
    <figure className="infographic" aria-label="Policy routes by amount">
      <svg viewBox="0 0 900 200" role="img" aria-labelledby="policy-title">
        <title id="policy-title">Three policy routes chosen by amount</title>
        {lanes.map(([range, title, caption, tone], index) => {
          const x = 20 + index * 298;
          return <g key={title} className="infographic-node" style={{ animationDelay: `${index * 0.12}s` }}>
            <rect x={x} y={30} width={270} height={120} rx={12} className={`lane lane-${tone}`} />
            <text x={x + 20} y={62} className="infographic-caption">{range}</text>
            <text x={x + 20} y={100} className="lane-title">{title}</text>
            <text x={x + 20} y={126} className="infographic-caption">{caption}</text>
          </g>;
        })}
        <text x={450} y={184} textAnchor="middle" className="infographic-caption">
          The most restrictive verdict wins. Policy is deterministic code; no model chooses the route.
        </text>
      </svg>
    </figure>
  );
}

/** Inline SVG: a checkpoint survives a restart, so the same paused state resumes in a new process. */
export function DurabilityInfographic() {
  return (
    <figure className="infographic" aria-label="A paused run survives a restart and resumes from its checkpoint">
      <svg viewBox="0 0 900 190" role="img" aria-labelledby="durable-title">
        <title id="durable-title">Process A stops, PostgreSQL keeps the checkpoint, process B resumes</title>
        <rect x={30} y={40} width={230} height={90} rx={12} className="chunk-box" />
        <text x={50} y={78} className="infographic-caption">Process A (paused)</text>
        <text x={50} y={102} className="infographic-caption">no thread held open</text>
        <rect x={335} y={40} width={230} height={90} rx={12} className="store-box" />
        <text x={355} y={78} className="infographic-caption">PostgreSQL checkpoint</text>
        <text x={355} y={102} className="infographic-caption">next node: approval</text>
        <rect x={640} y={40} width={230} height={90} rx={12} className="chunk-box" />
        <text x={660} y={78} className="infographic-caption">Process B (resumed)</text>
        <text x={660} y={102} className="infographic-caption">approve, then execute</text>
        <line x1={260} y1={85} x2={335} y2={85} className="infographic-link" />
        <line x1={565} y1={85} x2={640} y2={85} className="infographic-link" />
        <circle r={6} className="infographic-dot"><animateMotion dur="4s" repeatCount="indefinite"
          path="M 260 85 L 640 85" /></circle>
        <text x={450} y={168} textAnchor="middle" className="infographic-caption">
          The restart is invisible to the approver: the decision is applied to the saved state.
        </text>
      </svg>
    </figure>
  );
}

export function Architecture() {
  return <div className="architecture" aria-label="Authenticate, decide, execute, verify, settle">
    {[["01", "Authenticate", "Tenant and role from the key"], ["02", "Propose", "Untrusted output, validated"],
      ["03", "Decide", "Policy, then a named approver"], ["04", "Execute & verify", "One idempotent posting"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P08</span>
      <h1>{page}</h1><p>Durable state, human approval and compensation, and what this learning build does not claim.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / ORCHESTRATION</span>
        <h2>Pause for a human.<br />Resume without losing state.</h2>
        <p>A refund proposal runs as a LangGraph state machine. Policy decides whether it executes, waits for a named approver, or is denied. The pause is a checkpoint in PostgreSQL, so it survives a restart.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <PolicyInfographic />
      <DurabilityInfographic />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Interrupts, not polling</h2>
          <p>The approval node calls interrupt(). No thread waits for hours; the checkpoint is the only record of the pause.</p></article>
        <article className="card"><Layers className="teal" /><h2>One side effect</h2>
          <p>Execution is a single ledger write keyed by the request. Retries reuse the key, so a retry cannot post twice.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Untrusted by default</h2>
          <p>Model output and requester text are data. Extra fields are rejected, and instruction-like text forces human approval.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>Fixture planner by default. Live Azure was not verified here. No payment rails, no real ledger, no production certification.</p></article>
      </div>
      <Architecture />
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API container. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
