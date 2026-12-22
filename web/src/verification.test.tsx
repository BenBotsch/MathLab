import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import {
  NodeInspectorView,
  VerificationPanel,
} from "./components/NodeInspector";
import {
  highlightLean,
  leanMessages,
  parseAxiomReport,
  parseManifest,
  stepVerification,
} from "./verification";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-11-29T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

function events(check?: EventEnvelope): EventEnvelope[] {
  sequence = 0;
  const base = [
    envelope("proof.goal.created", { proof_node_id: "root", goal: "⊢ 1 = 1" }),
    envelope("proof.expansion.created", {
      expansion_id: "x1",
      goal_node_id: "root",
      action_kind: "TACTIC",
      action: "rfl",
      step_id: "s1",
    }),
    envelope("proof.goal.created", {
      proof_node_id: "sub",
      goal: "⊢ True",
      parent_node_id: "x1",
    }),
  ];
  return check ? [...base, check] : base;
}

const verified = () =>
  envelope("proof.step.verified", {
    step_id: "s1",
    verification_result_id: "vr1",
    artifact: "sha256:manifest",
  });

const ARTIFACTS: Record<string, string> = {
  "sha256:manifest": JSON.stringify({
    source: "sha256:source",
    log: "sha256:log",
    axiom_report: "sha256:axioms",
  }),
  "sha256:source": "theorem t : 1 = 1 := by\n  sorry -- todo",
  "sha256:log": JSON.stringify({
    exit_code: 1,
    timed_out: false,
    stdout: "/cases/t.lean:2:2: error: unsolved goals\n⊢ 1 = 1",
    stderr: "",
  }),
  "sha256:axioms": JSON.stringify({
    theorem: "t",
    axioms: ["propext", "sorryAx", "evil"],
    rejected: ["evil"],
    sorry: ["sorryAx"],
    extra_trust: [],
    custom: ["evil"],
  }),
};

function mockFetch() {
  const calls: string[] = [];
  const fn = (async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    const ref = decodeURIComponent(url.split("/artifacts/")[1] ?? "");
    const body = ARTIFACTS[ref];
    return new Response(body ?? "", { status: body === undefined ? 404 : 200 });
  }) as typeof fetch;
  return { fn, calls };
}

afterEach(cleanup);

describe("stepVerification", () => {
  it("is verified only with result id and manifest", () => {
    expect(stepVerification(events(verified()), "sub")).toEqual({
      status: "VERIFIED",
      stepId: "s1",
      resultId: "vr1",
      manifest: "sha256:manifest",
    });
    const noManifest = envelope("proof.step.verified", {
      step_id: "s1",
      verification_result_id: "vr1",
    });
    expect(stepVerification(events(noManifest), "x1").status).toBe("OPEN");
  });

  it("is open for the root goal and for unchecked steps", () => {
    expect(stepVerification(events(verified()), "root")).toEqual({
      status: "OPEN",
      stepId: null,
    });
    expect(stepVerification(events(), "sub").status).toBe("OPEN");
  });

  it("reports a rejection with its failure code", () => {
    const rejected = envelope("proof.step.rejected", {
      step_id: "s1",
      failure_code: "LEAN_ERROR",
    });
    expect(stepVerification(events(rejected), "sub")).toMatchObject({
      status: "REJECTED",
      failureCode: "LEAN_ERROR",
    });
  });
});

describe("artifact parsing", () => {
  it("rejects a manifest without source or log", () => {
    expect(() => parseManifest("{}")).toThrow();
    expect(() => parseManifest("[]")).toThrow();
  });

  it("reads Lean diagnostics with continuation lines", () => {
    expect(leanMessages(JSON.parse(ARTIFACTS["sha256:log"]!).stdout)).toEqual([
      {
        line: 2,
        column: 2,
        severity: "error",
        message: "unsolved goals\n⊢ 1 = 1",
      },
    ]);
  });

  it("reads the axiom report", () => {
    const report = parseAxiomReport(ARTIFACTS["sha256:axioms"]!);
    expect([report.sorry, report.rejected]).toEqual([["sorryAx"], ["evil"]]);
  });

  it("highlights keywords, comments and numbers without losing text", () => {
    const line = "  sorry -- todo 1";
    const tokens = highlightLean(line);
    expect(tokens.map((t) => t.text).join("")).toBe(line);
    expect(tokens.find((t) => t.text === "sorry")?.kind).toBe("keyword");
    expect(tokens.find((t) => t.kind === "comment")?.text).toBe("-- todo 1");
  });
});

describe("VerificationPanel", () => {
  it("shows a rejection and its failure code right after the node is selected", () => {
    const rejected = envelope("proof.step.rejected", {
      step_id: "s1",
      failure_code: "LEAN_ERROR",
    });
    render(<NodeInspectorView events={events(rejected)} nodeId="sub" />);
    const panel = screen.getByRole("region", { name: "Verifikation" });
    expect(panel.textContent).toContain("LEAN_ERROR");
    expect(panel.textContent).not.toContain("✓");
  });

  it("shows no check mark and no load button without proof", () => {
    render(<NodeInspectorView events={events()} nodeId="sub" />);
    const panel = screen.getByRole("region", { name: "Verifikation" });
    expect(within(panel).getByText(/Status offen/)).toBeTruthy();
    expect(panel.textContent).not.toContain("✓");
    expect(within(panel).queryByRole("button")).toBeNull();
  });

  it("loads code, log and axiom report only on request", async () => {
    const { fn, calls } = mockFetch();
    render(
      <VerificationPanel
        verification={stepVerification(events(verified()), "sub")}
        fetchFn={fn}
      />,
    );
    expect(screen.getByText(/✓ verifiziert/)).toBeTruthy();
    expect(calls).toHaveLength(0);
    fireEvent.click(
      screen.getByRole("button", { name: "Lean-Code und Logs laden" }),
    );
    const link = await screen.findByRole("link", { name: "Zeile 2:2" });
    expect(calls).toHaveLength(4);
    expect(link.getAttribute("href")).toBe("#lean-line-2");
    // The fragment is the address of the view, so the link must not change it (F-15.26).
    expect(fireEvent.click(link)).toBe(false);
    expect(
      document.getElementById("lean-line-2")?.hasAttribute("data-marked"),
    ).toBe(true);
    expect(screen.getByText("Der Beweis enthält sorry.")).toBeTruthy();
    expect(screen.getByText(/Nicht erlaubte Axiome: evil/)).toBeTruthy();
    expect(screen.getByText(/Exit-Code 1/)).toBeTruthy();
  });

  it("reports artifacts that cannot be loaded", async () => {
    const { fn } = mockFetch();
    render(
      <VerificationPanel
        verification={{
          status: "VERIFIED",
          stepId: "s1",
          resultId: "vr1",
          manifest: "sha256:missing",
        }}
        fetchFn={fn}
      />,
    );
    fireEvent.click(screen.getByRole("button"));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "nicht ladbar",
    );
  });
});
