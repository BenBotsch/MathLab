import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ProfileVersion } from "./api";
import { SystemConfiguration } from "./components/SystemConfiguration";

const HASH = `sha256:${"c".repeat(64)}`;

function version(n: number, modelVersion: string): ProfileVersion {
  return {
    ref: { name: "default", version: n, content_hash: HASH },
    profile: {
      provider: "anthropic",
      model: "claude",
      model_version: modelVersion,
      parameters: { temperature: 0 },
      methods: [],
      permissions: [],
    },
    created_at: "2026-12-08T12:00:00Z",
  };
}

function backend(
  requests: { method: string; url: string; body: string | null }[] = [],
  status = 200,
) {
  const versions = [version(1, "v1")];
  return ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    requests.push({ method, url, body: (init?.body as string | null) ?? null });
    if (method === "PUT") {
      if (status !== 200)
        return Promise.resolve(
          new Response(
            JSON.stringify({
              error: "VALIDATION_ERROR",
              message: "secrets do not belong in a configuration: api_key",
            }),
            { status },
          ),
        );
      versions.push(version(versions.length + 1, "v2"));
      const body = {
        version: versions[versions.length - 1],
        created: true,
        applies_to: "NEW_RUNS",
      };
      return Promise.resolve(new Response(JSON.stringify(body)));
    }
    const body = url.endsWith("/versions")
      ? versions
      : [
          {
            name: "default",
            latest: versions[versions.length - 1],
            applies_to: "NEW_RUNS",
          },
        ];
    return Promise.resolve(new Response(JSON.stringify(body)));
  }) as typeof fetch;
}

describe("SystemConfiguration", () => {
  afterEach(cleanup);

  it("lists profiles and their versions", async () => {
    render(<SystemConfiguration fetchFn={backend()} />);
    expect(
      await screen.findByRole("button", { name: "default v1" }),
    ).toBeTruthy();
    const table = await screen.findByRole("table", { name: "Versionen" });
    expect(await within(table).findByText("anthropic/claude@v1")).toBeTruthy();
    expect(screen.getByText(/gilt nur für neue Runs/)).toBeTruthy();
  });

  it("reports a version list that cannot be loaded and asks again (F-26.19)", async () => {
    const working = backend();
    let down = true;
    const fetchFn: typeof fetch = (input, init) =>
      down && String(input).endsWith("/versions")
        ? Promise.reject(new Error("versions down"))
        : working(input, init);
    render(<SystemConfiguration fetchFn={fetchFn} />);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Backend nicht erreichbar",
    );

    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Erneut laden" }));
    expect(await screen.findByText("anthropic/claude@v1")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("saves a new version and says it applies to new runs only", async () => {
    const requests: { method: string; url: string; body: string | null }[] = [];
    render(<SystemConfiguration fetchFn={backend(requests)} />);
    const field = await screen.findByLabelText("Modellversion");
    fireEvent.change(field, { target: { value: "v2" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Neue Version speichern" }),
    );
    const status = await screen.findByRole("status");
    expect(status.textContent).toMatch(/Version 2 gespeichert/);
    expect(status.textContent).toMatch(/Laufende Runs behalten ihre Version/);
    const put = requests.find((r) => r.method === "PUT");
    expect(put?.url).toMatch(/\/profiles\/default$/);
    expect(JSON.parse(put?.body ?? "{}")).toMatchObject({
      model_version: "v2",
    });
    expect(
      await screen.findByRole("button", { name: "default v2" }),
    ).toBeTruthy();
  });

  it("shows the server's refusal of a secret", async () => {
    render(<SystemConfiguration fetchFn={backend([], 422)} />);
    await screen.findByLabelText("Modellversion");
    fireEvent.click(
      screen.getByRole("button", { name: "Neue Version speichern" }),
    );
    expect((await screen.findByRole("alert")).textContent).toMatch(/secrets/);
  });

  it("rejects invalid JSON parameters without a request", async () => {
    const requests: { method: string; url: string; body: string | null }[] = [];
    render(<SystemConfiguration fetchFn={backend(requests)} />);
    const params = await screen.findByLabelText(/Parameter/);
    fireEvent.change(params, { target: { value: "{" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Neue Version speichern" }),
    );
    expect((await screen.findByRole("alert")).textContent).toMatch(
      /kein gültiges JSON/,
    );
    expect(requests.some((r) => r.method === "PUT")).toBe(false);
  });
});
