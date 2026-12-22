import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunTable } from "./components/RunTable";
import { onNotice, type NoticeInput } from "./notices";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const run = {
  run_id: "0b6c-1",
  status: "RUNNING" as const,
  last_sequence: 4,
  title: "Odd sums",
  started_at: "2026-12-22T12:00:00Z",
};

function show(onSelect = vi.fn()) {
  render(
    <RunTable
      runs={[run, { ...run, run_id: "old", title: null, started_at: null }]}
      selected={null}
      compared={[]}
      onSelect={onSelect}
      onToggleCompared={() => {}}
    />,
  );
  return onSelect;
}

describe("run list (F-15.27)", () => {
  it("lists the newest run first", () => {
    const at = (day: number) => ({
      ...run,
      run_id: `r${day}`,
      title: `day ${day}`,
      started_at: `2026-12-0${day}T12:00:00Z`,
    });
    render(
      <RunTable
        runs={[at(2), at(3), { ...at(4), started_at: null }, at(1)]}
        selected={null}
        compared={[]}
        onSelect={() => {}}
        onToggleCompared={() => {}}
      />,
    );
    const titles = [...document.querySelectorAll(".run-select")].map(
      (b) => b.textContent,
    );
    expect(titles).toEqual(["day 3", "day 2", "day 1", "day 4"]);
  });

  it("shows title, start time and status of each run", () => {
    const onSelect = show();
    const [, first, old] = screen.getAllByRole("row");
    expect(first?.textContent).toContain("Odd sums");
    expect(first?.textContent).toContain("2026");
    expect(first?.textContent).toContain("RUNNING");
    expect(first?.querySelector("time")?.dateTime).toBe(run.started_at);
    expect(old?.textContent).toContain("Ohne Titel");
    expect(old?.textContent).toContain("unbekannt");
    fireEvent.click(screen.getByRole("button", { name: "Odd sums" }));
    expect(onSelect).toHaveBeenCalledWith("0b6c-1");
  });

  it("keeps the run ID visible and copies it", async () => {
    const writeText = vi.fn(async () => {});
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const notices: NoticeInput[] = [];
    const stop = onNotice((n) => notices.push(n));
    show();
    expect(screen.getByText("0b6c-1")).toBeTruthy();
    const copy = () =>
      act(async () => {
        fireEvent.click(
          screen.getByRole("button", { name: "Run-ID 0b6c-1 kopieren" }),
        );
      });
    await copy();
    expect(writeText).toHaveBeenCalledWith("0b6c-1");
    writeText.mockRejectedValueOnce(new Error("denied"));
    await copy();
    expect(notices.map((n) => n.kind)).toEqual(["success", "error"]);
    stop();
  });
});
