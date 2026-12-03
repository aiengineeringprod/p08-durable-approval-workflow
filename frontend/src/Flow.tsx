import { activeStepIndex, flowSteps, FLOW_LABELS } from "./logic";
import type { FlowState } from "./logic";
import type { RequestView } from "./types";

const NODE_X = [90, 270, 450, 630, 810];
const ICON: Record<FlowState, string> = { done: "✓", active: "●", pending: "○", skipped: "–", blocked: "✕" };

/**
 * Animated approval flow: request, pending, approve or deny, resume, settle.
 * Node states come from flowSteps(), which is derived from the persisted request. The moving
 * marker slides to the active step; CSS disables all motion under prefers-reduced-motion.
 */
export default function Flow({ view }: { view: RequestView | null }) {
  const steps = flowSteps(view);
  const index = activeStepIndex(steps);
  const label = view ? `Approval flow for ${view.status.replaceAll("_", " ")}` : "Approval flow, no request selected";
  return (
    <figure className="flow" aria-label={label} data-active-step={FLOW_LABELS[index]}>
      <svg viewBox="0 0 900 190" role="img" aria-labelledby="flow-title">
        <title id="flow-title">{label}</title>
        <line className="flow-rail" x1={NODE_X[0]} y1={70} x2={NODE_X[4]} y2={70} />
        {steps.map((step, i) => (
          <g key={step.label} className={`flow-node flow-${step.state}`} data-stage={step.label}
            data-status={step.state} style={{ animationDelay: `${i * 0.1}s` }}>
            <circle cx={NODE_X[i]} cy={70} r={30} />
            <text x={NODE_X[i]} y={77} textAnchor="middle" className="flow-icon">{ICON[step.state]}</text>
            <text x={NODE_X[i]} y={122} textAnchor="middle" className="flow-label">{step.label}</text>
          </g>
        ))}
        <g className="flow-marker" style={{ transform: `translateX(${NODE_X[index] - NODE_X[0]}px)` }}>
          <circle cx={NODE_X[0]} cy={70} r={9} />
        </g>
        <text x={450} y={172} textAnchor="middle" className="flow-caption">
          {view?.status === "pending_approval"
            ? "Paused: the graph state is saved in PostgreSQL. Nothing is held in memory."
            : "Each step is recorded. A denial or cancellation stops before any ledger write."}
        </text>
      </svg>
    </figure>
  );
}
