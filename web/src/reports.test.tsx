import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NO_LEAN_SOURCE } from "./components/ReportExport";
import { ResearchReports } from "./components/ResearchReports";

const SECTIONS = [
  "Problem as submitted",
  "Formal target statement",
  "Definitions and proof methods",
  "Verification status and axiom report",
  "Explanations",
  "Diagrams and simulations",
  "Referenced sources",
  "Attempts and comparison of results",
];

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });

const version = (number: number) => ({
  report_id: `id${number}`,
  version: number,
  created_at: "2026-12-25T10:00:00Z",
  complete: number === 2,
});

function server(reports = [version(1), version(2)]) {
  const asked: string[] = [];
  const fetchFn: typeof fetch = async (input) => {
    const url = String(input);
    asked.push(url);
    if (url.endsWith("/runs"))
      return json({ runs: [{ run_id: "r1", title: "Primes" }] });
    if (url.endsWith("/reports")) return json({ run_id: "r1", reports });
    if (url.endsWith("/preview"))
      return json({
        blocks: [
          { kind: "title", text: `Report ${url.split("/").at(-2)}` },
          ...SECTIONS.map((text) => ({ kind: "section", text })),
          { kind: "item", text: "one" },
          { kind: "code", text: "<script>alert(1)</script>" },
        ],
      });
    if (url.endsWith("format=lean"))
      return json(
        {
          error: "NOT_FOUND",
          message: "the report has no proof with a confirmed source",
        },
        404,
      );
    return new Response("file", { status: 200 });
  };
  return { asked, fetchFn };
}

const saved: string[] = [];

beforeEach(() => {
  saved.length = 0;
  URL.createObjectURL = () => "blob:report";
  URL.revokeObjectURL = () => undefined;
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Research Reports (F-21.08)", () => {
  it("lists the versions and previews all eight contents of the newest", async () => {
    render(<ResearchReports fetchFn={server().fetchFn} />);
    expect(await screen.findByText("Report 2")).toBeTruthy();
    for (const name of SECTIONS)
      expect(screen.getByRole("heading", { name })).toBeTruthy();
    expect(screen.getByText("<script>alert(1)</script>")).toBeTruthy();
    expect(document.querySelector("script")).toBeNull();
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((row) => row.firstChild?.textContent)).toEqual(["2", "1"]);
    fireEvent.click(screen.getByRole("button", { name: "Version 1 anzeigen" }));
    expect(await screen.findByText("Report 1")).toBeTruthy();
  });

  it("downloads the shown version in every format", async () => {
    const { asked, fetchFn } = server();
    render(<ResearchReports fetchFn={fetchFn} />);
    await screen.findByText("Report 2");
    for (const [label, format, suffix] of [
      ["Markdown", "markdown", "md"],
      ["LaTeX", "latex", "tex"],
      ["PDF", "pdf", "pdf"],
    ] as const) {
      const button = screen.getByRole("button", { name: label });
      await waitFor(() => expect(button).toHaveProperty("disabled", false));
      fireEvent.click(button);
      await waitFor(() => expect(saved).toContain(`report-r1-v2.${suffix}`));
      expect(asked).toContain(
        `/api/v1/runs/r1/reports/2/export?format=${format}`,
      );
    }
  });

  it("says why there is no Lean export instead of saving a file", async () => {
    render(<ResearchReports fetchFn={server().fetchFn} />);
    await screen.findByText("Report 2");
    fireEvent.click(screen.getByRole("button", { name: "Lean" }));
    expect(await screen.findByText(NO_LEAN_SOURCE)).toBeTruthy();
    expect(saved).toEqual([]);
  });

  it("says when a run has no report and finds one on reload", async () => {
    const reports: ReturnType<typeof version>[] = [];
    render(<ResearchReports fetchFn={server(reports).fetchFn} />);
    expect(await screen.findByText(/noch keinen Bericht/)).toBeTruthy();
    reports.push(version(1));
    fireEvent.click(screen.getByRole("button", { name: "Liste neu laden" }));
    expect(await screen.findByText("Report 1")).toBeTruthy();
  });

  it("follows a run named from outside", async () => {
    const fetchFn: typeof fetch = async (input) =>
      String(input).endsWith("/runs")
        ? json({ runs: [{ run_id: "r1" }, { run_id: "r2" }] })
        : json({ reports: [] });
    const { rerender } = render(
      <ResearchReports fetchFn={fetchFn} initialRunId="r1" />,
    );
    await screen.findByText(/noch keinen Bericht/);
    rerender(<ResearchReports fetchFn={fetchFn} initialRunId="r2" />);
    expect(screen.getByRole("combobox")).toHaveProperty("value", "r2");
  });
});
