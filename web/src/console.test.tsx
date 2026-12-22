import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventEnvelope } from "./api";
import { ConsoleView } from "./components/Console";
import { Timeline } from "./components/Timeline";
import { consoleEntries, logLines } from "./console";

const LOG_REF = `sha256:${"a".repeat(64)}`;
const MANIFEST_REF = `sha256:${"b".repeat(64)}`;

function envelope(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  extra: Partial<EventEnvelope> = {},
): EventEnvelope {
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-12-01T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
    ...extra,
  };
}

const EVENTS = [
  envelope(1, "run.created", { statement_hash: `sha256:${"c".repeat(64)}` }),
  envelope(2, "proof.step.rejected", { log: LOG_REF, tactic: "simp" }),
  envelope(
    3,
    "proof.step.verified",
    {},
    {
      verification_artifact_id: MANIFEST_REF,
    },
  ),
];

function artifactFetch(texts: Record<string, string>) {
  return vi.fn(async (url: string | URL | Request) => {
    const ref = decodeURIComponent(String(url).split("/artifacts/")[1] ?? "");
    const text = texts[ref];
    return text === undefined
      ? new Response("missing", { status: 404 })
      : new Response(text, { status: 200 });
  });
}

afterEach(cleanup);

describe("consoleEntries", () => {
  it("lists artifact references of payload fields and verification artifacts", () => {
    expect(
      consoleEntries(EVENTS).map((e) => [e.event.sequence, e.field, e.ref]),
    ).toEqual([
      [2, "log", LOG_REF],
      [3, "verification_artifact_id", MANIFEST_REF],
    ]);
  });

  it("ignores statement hashes and strings that are no artifact reference", () => {
    const events = [
      envelope(1, "x", { statement_hash: LOG_REF, note: "sha256:abc" }),
    ];
    expect(consoleEntries(events)).toEqual([]);
  });
});

describe("logLines", () => {
  it("splits on any line break and drops a trailing empty line", () => {
    expect(logLines("a\r\nb\rc\n")).toEqual(["a", "b", "c"]);
    expect(logLines("")).toEqual([""]);
  });
});

describe("ConsoleView", () => {
  it("loads a log only when its entry is opened", async () => {
    const fetchFn = artifactFetch({
      [LOG_REF]: "error: simp failed\nline 2\n",
    });
    render(<ConsoleView events={EVENTS} fetchFn={fetchFn} />);
    expect(fetchFn).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: /proof\.step\.rejected/ }),
    );
    const log = await screen.findByRole("region", {
      name: /Log proof\.step\.rejected · log/,
    });
    expect(await within(log).findByText("error: simp failed")).toBeTruthy();
    expect(fetchFn).toHaveBeenCalledTimes(1);
    expect(String(fetchFn.mock.calls[0]?.[0])).toContain(
      encodeURIComponent(LOG_REF),
    );
  });

  it("renders only the visible lines of a long log", async () => {
    const text = Array.from({ length: 10_000 }, (_, i) => `line ${i}`).join(
      "\n",
    );
    render(
      <ConsoleView
        events={EVENTS}
        fetchFn={artifactFetch({ [LOG_REF]: text })}
      />,
    );
    fireEvent.click(
      screen.getByRole("button", { name: /proof\.step\.rejected/ }),
    );
    const lines = await screen.findByRole("list", { name: "Logzeilen" });
    await within(lines).findByText("line 0");
    const rows = within(lines).getAllByRole("listitem");
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.length).toBeLessThan(100);
    expect(within(lines).queryByText("line 9999")).toBeNull();
  });

  it("reports a log that cannot be loaded", async () => {
    render(<ConsoleView events={EVENTS} fetchFn={artifactFetch({})} />);
    fireEvent.click(
      screen.getByRole("button", { name: /proof\.step\.rejected/ }),
    );
    expect((await screen.findByRole("alert")).textContent).toContain(LOG_REF);
  });

  it("loads the log again on request and then shows it (F-26.19)", async () => {
    const answers: Record<string, string> = {};
    render(<ConsoleView events={EVENTS} fetchFn={artifactFetch(answers)} />);
    fireEvent.click(
      screen.getByRole("button", { name: /proof\.step\.rejected/ }),
    );
    await screen.findByRole("alert");

    answers[LOG_REF] = "now there";
    fireEvent.click(screen.getByRole("button", { name: "Erneut laden" }));
    expect(await screen.findByText("now there")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no input, so it cannot run commands", () => {
    render(<ConsoleView events={EVENTS} fetchFn={artifactFetch({})} />);
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("says so when no event references a log", () => {
    render(<ConsoleView events={[EVENTS[0]!]} fetchFn={artifactFetch({})} />);
    expect(screen.getByText("Keine Logs oder Toolausgaben.")).toBeTruthy();
  });
});

describe("console tab of the timeline zone", () => {
  const fetchFn: typeof fetch = async (input) => {
    const url = new URL(String(input), "http://x");
    if (url.pathname.endsWith("/stream"))
      return new Promise<Response>(() => {});
    if (url.pathname.includes("/artifacts/"))
      return new Response("tool output");
    const after = Number(url.searchParams.get("after"));
    return new Response(
      JSON.stringify(EVENTS.filter((e) => e.sequence > after)),
    );
  };

  it("switches to the console and back without losing the timeline filter", async () => {
    render(<Timeline runId="run-1" fetchFn={fetchFn} retryMs={60_000} />);
    const search = await screen.findByRole("searchbox");
    fireEvent.change(search, { target: { value: "simp" } });

    fireEvent.click(screen.getByRole("tab", { name: "Console" }));
    fireEvent.click(
      screen.getByRole("button", { name: /proof\.step\.rejected/ }),
    );
    expect(await screen.findByText("tool output")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Timeline" }));
    expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe(
      "simp",
    );
    expect(
      screen.queryByRole("list", { name: "Logs und Toolausgaben" }),
    ).toBeNull();
  });
});
