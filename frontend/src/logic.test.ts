import { describe, expect, it } from "vitest";
import {
  activeStepIndex, canCancel, canDecide, describeOutcome, flowSteps, routeFor, validateRequest,
} from "./logic";
import type { RequestView } from "./types";

const states = (steps: ReturnType<typeof flowSteps>) => steps.map((step) => step.state);

describe("approval flow derivation", () => {
  it("shows all steps pending before a request exists", () => {
    expect(states(flowSteps(null))).toEqual(["pending", "pending", "pending", "pending", "pending"]);
  });

  it("skips approval steps for automatic execution", () => {
    const steps = flowSteps({ status: "completed", route: "execute", decision: null });
    expect(states(steps)).toEqual(["done", "skipped", "skipped", "done", "active"]);
  });

  it("pauses at pending approval with the request marked active", () => {
    const steps = flowSteps({ status: "pending_approval", route: "approval", decision: null });
    expect(states(steps)).toEqual(["done", "active", "pending", "pending", "pending"]);
    expect(activeStepIndex(steps)).toBe(1);
  });

  it("moves through decide and resume after approval", () => {
    const running = flowSteps({ status: "running", route: "approval", decision: "approve" });
    expect(states(running)).toEqual(["done", "done", "done", "active", "pending"]);
    const finished = flowSteps({ status: "completed", route: "approval", decision: "approve" });
    expect(states(finished)).toEqual(["done", "done", "done", "done", "active"]);
  });

  it("blocks resume and settles on denial", () => {
    const steps = flowSteps({ status: "denied", route: "approval", decision: "deny" });
    expect(states(steps)).toEqual(["done", "done", "blocked", "skipped", "active"]);
  });
});

describe("authorisation hints", () => {
  it("lets an approver decide only other people's requests", () => {
    expect(canDecide("approver", "approver-1", "requester-1")).toBe(true);
    expect(canDecide("approver", "requester-1", "requester-1")).toBe(false);
    expect(canDecide("requester", "requester-1", "requester-1")).toBe(false);
    expect(canDecide(undefined, undefined, "requester-1")).toBe(false);
  });

  it("lets only the owning requester withdraw", () => {
    expect(canCancel("requester", "requester-1", "requester-1")).toBe(true);
    expect(canCancel("requester", "requester-2", "requester-1")).toBe(false);
    expect(canCancel("approver", "approver-1", "requester-1")).toBe(false);
  });
});

describe("routing and validation", () => {
  it("mirrors the server thresholds at their boundaries", () => {
    expect(routeFor(5000)).toBe("execute");
    expect(routeFor(5001)).toBe("approval");
    expect(routeFor(50000)).toBe("approval");
    expect(routeFor(50001)).toBe("deny");
  });

  it("rejects malformed request input before it is sent", () => {
    const base = { amountCents: 1200, reason: "Duplicate charge", purpose: "Refund customer", subjectRef: "acct-1042" };
    expect(validateRequest(base)).toBeNull();
    expect(validateRequest({ ...base, amountCents: 0 })).toMatch(/whole amount/);
    expect(validateRequest({ ...base, amountCents: 1.5 })).toMatch(/whole amount/);
    expect(validateRequest({ ...base, reason: "abc" })).toMatch(/5 characters/);
    expect(validateRequest({ ...base, subjectRef: "ab" })).toMatch(/Account reference/);
    expect(validateRequest({ ...base, subjectRef: "acct; drop" })).toMatch(/Account reference/);
  });
});

describe("outcome wording", () => {
  const view = (overrides: Partial<RequestView>): RequestView => ({
    id: "x", tenant_id: "t", caller_id: "c", purpose: "p", action_type: "issue_refund",
    subject_ref: "acct-1", amount_cents: 1, currency: "USD", status: "running", route: "execute",
    decision: null, approver_id: null, error_code: null, ledger_entry_id: null, compensated: false,
    flags: [], deadline_seconds: 10, expires_at: null, decided_at: null, trace_id: "t", request_id: null,
    created_at: "", updated_at: "", evidence_reference: "", ...overrides,
  });

  it("never claims a posting that did not happen", () => {
    expect(describeOutcome(view({ status: "denied", error_code: "AMOUNT_ABOVE_CEILING" }))).toMatch(/never queued/);
    expect(describeOutcome(view({ status: "unknown_outcome" }))).toMatch(/Nothing is retried blindly/);
    expect(describeOutcome(view({ status: "compensated" }))).toMatch(/reversing ledger entry/);
  });
});
