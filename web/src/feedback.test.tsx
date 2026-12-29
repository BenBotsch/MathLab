import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import {
  ApiRequestError,
  listRuns,
  READ_TIMEOUT_MS,
  saveProfile,
  STREAM_IDLE_MS,
  watchRun,
  WRITE_TIMEOUT_MS,
} from "./api";
import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { MUTE_MS, Notices, SUCCESS_MS } from "./components/Notices";
import { errorText } from "./errorText";
import { publishNotice } from "./notices";
import { subscribeRun } from "./runStream";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const json =
  (body: unknown, status = 200): typeof fetch =>
  async () =>
    new Response(JSON.stringify(body), { status });
const silent: typeof fetch = () => new Promise<Response>(() => {});
const profile = {} as Parameters<typeof saveProfile>[1];
const text = () => document.querySelector(".notices")?.textContent ?? "";
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeAll(() => loadViews("#/active-runs"), LOAD_HOOK_MS);

describe("action feedback (F-15.29)", () => {
  it("announces a successful write and removes the message again", async () => {
    vi.useFakeTimers();
    render(<Notices onReload={() => {}} />);
    await act(() => saveProfile("a", profile, json({})));
    expect(text()).toContain("Profil gespeichert.");
    await tick(SUCCESS_MS);
    expect(text()).toBe("");
  });

  it("names the trace ID of a failed read and keeps the message", async () => {
    vi.useFakeTimers();
    render(<Notices onReload={() => {}} />);
    const fetchFn = json(
      { error: "UNAVAILABLE", message: "down", trace_id: "t-1" },
      503,
    );
    let error: unknown;
    await act(() => listRuns(fetchFn).catch((e: unknown) => (error = e)));
    expect(errorText(error)).toBe(
      "Dienst nicht verfügbar: down (Trace-ID t-1)",
    );
    await tick(SUCCESS_MS);
    expect(text()).toContain("Dienst nicht verfügbar: down (Trace-ID t-1)");
    fireEvent.click(screen.getByRole("button", { name: "Meldung schließen" }));
    expect(text()).toBe("");
  });

  it("takes the trace ID from the header without a JSON body", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response("<html>", {
        status: 502,
        headers: { "X-Trace-Id": "t-2" },
      });
    await expect(listRuns(fetchFn)).rejects.toMatchObject({ traceId: "t-2" });
  });

  it("ends an unanswered read and offers to load again", async () => {
    vi.useFakeTimers();
    const reload = vi.fn();
    render(<Notices onReload={reload} />);
    const failed = expect(listRuns(silent)).rejects.toBeInstanceOf(
      ApiRequestError,
    );
    await tick(READ_TIMEOUT_MS);
    await failed;
    expect(text()).toContain("nicht rechtzeitig geantwortet");
    fireEvent.click(screen.getByRole("button", { name: "Neu laden" }));
    expect(reload).toHaveBeenCalledOnce();
  });

  it("says that the outcome of an unanswered write is open", async () => {
    vi.useFakeTimers();
    let sent: RequestInit | undefined;
    const fetchFn: typeof fetch = (_input, init) => {
      sent = init;
      return new Promise<Response>(() => {});
    };
    render(<Notices onReload={() => {}} />);
    const failed = saveProfile("a", profile, fetchFn).catch((e: unknown) => e);
    await tick(WRITE_TIMEOUT_MS);
    const traceId = new Headers(sent?.headers).get("X-Trace-Id");
    expect(traceId).toBeTruthy();
    expect(sent?.signal?.aborted).toBe(true);
    expect(await failed).toMatchObject({ error: "TIMEOUT", traceId });
    // Announced by the request itself: the sending control may be gone by now.
    expect(text()).toContain("Ob die Aktion ausgeführt wurde, ist offen");
    expect(text()).toContain(traceId);
    expect(screen.queryByRole("button", { name: "Neu laden" })).toBeNull();
  });

  it("keeps a closed error closed while the load keeps failing", async () => {
    vi.useFakeTimers();
    render(<Notices onReload={() => {}} />);
    const fail = json({ error: "UNAVAILABLE", message: "down" }, 503);
    const load = () => act(() => listRuns(fail).catch(() => {}));
    await load();
    const shown = document.querySelector(".notice");
    await load();
    expect(document.querySelector(".notice")).toBe(shown);
    fireEvent.click(screen.getByRole("button", { name: "Meldung schließen" }));
    await load();
    expect(text()).toBe("");
    await tick(MUTE_MS);
    await load();
    expect(text()).toContain("down");
  });

  it("drops successes before an unread error", async () => {
    render(<Notices onReload={() => {}} />);
    await act(() => listRuns(json({ message: "unread" }, 500)).catch(() => {}));
    act(() => {
      for (const n of [1, 2, 3, 4, 5])
        publishNotice({ kind: "success", text: `done ${n}` });
    });
    expect(text()).toContain("unread");
    expect(document.querySelectorAll(".notice")).toHaveLength(4);
  });

  it("repeats the load without discarding what is typed", async () => {
    let loads = 0;
    const fetchFn: typeof fetch = async () => {
      loads += 1;
      return new Response(JSON.stringify({ runs: [] }));
    };
    window.location.hash = "#/active-runs";
    render(<App fetchFn={fetchFn} />);
    await screen.findByText("Keine Runs vorhanden.");
    const field = screen.getByRole("group", { name: "Detailtiefe" });
    const before = loads;
    act(() => publishNotice({ kind: "error", text: "late", retry: true }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Neu laden" }));
    });
    expect(loads).toBeGreaterThan(before);
    // The same element: the view was not mounted again.
    expect(screen.getByRole("group", { name: "Detailtiefe" })).toBe(field);
  });
});

describe("lost event stream (F-15.29)", () => {
  it("is shown until the stream stands again", async () => {
    vi.useFakeTimers();
    let up = false;
    const fetchFn: typeof fetch = async (input) => {
      if (!String(input).includes("/stream")) return new Response("[]");
      return up
        ? new Response(new ReadableStream({ start() {} }))
        : new Response("", { status: 503 });
    };
    render(<Notices onReload={() => {}} />);
    let leave = () => {};
    act(() => {
      leave = subscribeRun("r1", { onLoad() {}, onEvents() {} }, fetchFn, 100);
    });
    await tick(10);
    expect(text()).toContain("Ereignisstrom unterbrochen");
    up = true;
    await tick(100);
    expect(text()).not.toContain("Ereignisstrom");
    up = false;
    await tick(STREAM_IDLE_MS + 200);
    expect(text()).toContain("Ereignisstrom unterbrochen");
    act(() => leave());
    expect(text()).not.toContain("Ereignisstrom");
  });

  it("keeps a stream that sends keep-alives", async () => {
    vi.useFakeTimers();
    let connections = 0;
    const fetchFn: typeof fetch = async () => {
      connections += 1;
      let timer: ReturnType<typeof setInterval>;
      return new Response(
        new ReadableStream({
          start(stream) {
            timer = setInterval(
              () => stream.enqueue(new TextEncoder().encode(": ping\n\n")),
              15_000,
            );
          },
          cancel: () => clearInterval(timer),
        }),
      );
    };
    const controller = new AbortController();
    void watchRun("r1", () => {}, controller.signal, fetchFn, 100);
    await vi.advanceTimersByTimeAsync(3 * STREAM_IDLE_MS);
    expect(connections).toBe(1);
    controller.abort();
  });

  it("reconnects a stream that stays silent", async () => {
    vi.useFakeTimers();
    const states: boolean[] = [];
    const controller = new AbortController();
    void watchRun(
      "r1",
      () => {},
      controller.signal,
      async () => new Response(new ReadableStream({ start() {} })),
      100,
      0,
      (connected) => states.push(connected),
    );
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_MS + 200);
    expect(states).toEqual([true, false, true]);
    controller.abort();
  });
});

describe("rendering errors (F-15.29)", () => {
  it("stay in their area and can be retried", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let broken = true;
    const Area = () => {
      if (broken) throw new Error("boom");
      return <p>ok</p>;
    };
    render(
      <>
        <ErrorBoundary label="Die Timeline">
          <Area />
        </ErrorBoundary>
        <button type="button">daneben</button>
      </>,
    );
    expect(screen.getByRole("alert").textContent).toBe(
      "Die Timeline kann nicht dargestellt werden.",
    );
    expect(screen.getByRole("button", { name: "daneben" })).toBeTruthy();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Erneut versuchen" }));
    expect(screen.getByText("ok")).toBeTruthy();
    vi.restoreAllMocks();
  });

  it("try again when the subject changes", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const Area = ({ run }: { run: string }) => {
      if (run === "a") throw new Error("boom");
      return <p>run {run}</p>;
    };
    const view = (run: string) => (
      <ErrorBoundary resetKey={run} label="Der Run">
        <Area run={run} />
      </ErrorBoundary>
    );
    const { rerender } = render(view("a"));
    rerender(view("b"));
    expect(screen.getByText("run b")).toBeTruthy();
    vi.restoreAllMocks();
  });
});
