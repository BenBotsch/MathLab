import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useLoad } from "./useLoad";

interface Call {
  path: string;
  signal: AbortSignal;
  answer: (body: string) => void;
  fail: (error: Error) => void;
}

/** A fetch whose answers the test gives by hand. */
function manualFetch() {
  const calls: Call[] = [];
  const fetchFn = vi.fn(
    (input: RequestInfo | URL, init?: RequestInit) =>
      new Promise<Response>((resolve, reject) => {
        calls.push({
          path: String(input),
          signal: init?.signal as AbortSignal,
          answer: (body) => resolve(new Response(body)),
          fail: reject,
        });
      }),
  );
  return { calls, fetchFn: fetchFn as unknown as typeof fetch };
}

function render(key: string | null = "a", own?: AbortSignal) {
  const { calls, fetchFn } = manualFetch();
  const hook = renderHook(
    ({ key }) =>
      useLoad(
        async (f) =>
          (await f(`/${key}`, own ? { signal: own } : undefined)).text(),
        fetchFn,
        key,
      ),
    { initialProps: { key } },
  );
  const call = (index: number) => calls[index] as Call;
  return { ...hook, calls, call };
}

const settle = async (change: () => void) => {
  await act(async () => change());
};

describe("useLoad", () => {
  it("reports loading, then the data", async () => {
    const { result, call } = render();
    expect(result.current).toMatchObject({ loading: true, data: undefined });
    await settle(() => call(0).answer("first"));
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current).toMatchObject({ data: "first", error: undefined });
  });

  it("reports an error and asks again on reload", async () => {
    const { result, call, calls } = render();
    await settle(() => call(0).fail(new Error("down")));
    expect(result.current.error).toEqual(new Error("down"));
    expect(result.current.loading).toBe(false);

    await settle(() => result.current.reload());
    expect(result.current).toMatchObject({ loading: true, error: undefined });
    expect(calls).toHaveLength(2);
    await settle(() => call(1).answer("second"));
    await waitFor(() => expect(result.current.data).toBe("second"));
  });

  it("keeps the data while a reload runs and when it fails", async () => {
    const { result, call } = render();
    await settle(() => call(0).answer("first"));
    await waitFor(() => expect(result.current.data).toBe("first"));
    await settle(() => result.current.reload());
    expect(result.current).toMatchObject({ loading: true, data: "first" });
    await settle(() => call(1).fail(new Error("down")));
    expect(result.current).toMatchObject({ loading: false, data: "first" });
    expect(result.current.error).toEqual(new Error("down"));
  });

  it("asks again for a new version and keeps the data meanwhile", async () => {
    const { calls, fetchFn } = manualFetch();
    const { result, rerender } = renderHook(
      ({ version }) =>
        useLoad(async (f) => (await f("/a")).text(), fetchFn, "a", version),
      { initialProps: { version: 1 } },
    );
    await settle(() => calls[0]?.answer("first"));
    await waitFor(() => expect(result.current.data).toBe("first"));
    rerender({ version: 2 });
    expect(result.current).toMatchObject({ loading: true, data: "first" });
    expect(calls).toHaveLength(2);

    await settle(() => calls[1]?.fail(new Error("down")));
    rerender({ version: 3 });
    expect(result.current.error).toEqual(new Error("down"));
    await settle(() => result.current.reload());
    expect(result.current.error).toBeUndefined();
  });

  it("aborts the request of an old key and ignores its answer", async () => {
    const { result, rerender, call } = render();
    rerender({ key: "b" });
    expect(call(0).signal.aborted).toBe(true);
    expect(call(1).path).toBe("/b");
    await settle(() => call(1).answer("of b"));
    await settle(() => call(0).answer("of a"));
    await waitFor(() => expect(result.current.data).toBe("of b"));
  });

  it("does not show the data of another key", async () => {
    const { result, rerender, call } = render();
    await settle(() => call(0).answer("of a"));
    await waitFor(() => expect(result.current.data).toBe("of a"));
    rerender({ key: "b" });
    expect(result.current).toMatchObject({ loading: true, data: undefined });
  });

  it("aborts on unmount", () => {
    const { unmount, call } = render();
    unmount();
    expect(call(0).signal.aborted).toBe(true);
  });

  it("still ends a request when the caller's own signal aborts", () => {
    const own = new AbortController();
    const { call } = render("a", own.signal);
    own.abort();
    expect(call(0).signal.aborted).toBe(true);
  });

  it("loads nothing without a key and loads again when it returns", async () => {
    const { result, rerender, calls, call } = render(null);
    expect(result.current.loading).toBe(false);
    expect(calls).toHaveLength(0);
    rerender({ key: "a" });
    await settle(() => call(0).answer("first"));
    rerender({ key: null });
    rerender({ key: "a" });
    expect(result.current.loading).toBe(true);
    expect(calls).toHaveLength(2);
  });
});
