import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Button } from "./Button";
import { DataTable } from "./DataTable";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { Field } from "./Field";
import { Panel } from "./Panel";

afterEach(cleanup);

/** A form that counts how often it is sent. */
function form(onSubmit: () => void, button: React.ReactNode) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      {button}
    </form>
  );
}

describe("Button", () => {
  it("does not send its form unless it says so", () => {
    const sent = vi.fn();
    render(form(sent, <Button>Plain</Button>));
    fireEvent.click(screen.getByRole("button", { name: "Plain" }));
    expect(sent).not.toHaveBeenCalled();
    cleanup();

    render(form(sent, <Button type="submit">Send</Button>));
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(sent).toHaveBeenCalledTimes(1);
  });
});

describe("Field", () => {
  it("names its control by the label", () => {
    render(
      <Field label="Titel">
        <input />
      </Field>,
    );
    expect(screen.getByLabelText("Titel").tagName).toBe("INPUT");
  });

  it("can put the control before the label", () => {
    const { container } = render(
      <Field label="Ja" controlFirst>
        <input type="checkbox" />
      </Field>,
    );
    expect(container.querySelector("label")?.firstElementChild?.tagName).toBe(
      "INPUT",
    );
    expect(screen.getByRole("checkbox", { name: "Ja" })).toBeTruthy();
  });
});

describe("Panel", () => {
  it("is a named region with a heading of the given level", () => {
    render(
      <Panel label="Varianten" level={4}>
        Inhalt
      </Panel>,
    );
    expect(screen.getByRole("region", { name: "Varianten" })).toBeTruthy();
    expect(
      screen.getByRole("heading", { level: 4, name: "Varianten" }),
    ).toBeTruthy();
  });

  it("may show another title than its name", () => {
    render(
      <Panel label="Liste" title="Offene (2)" level={2}>
        Inhalt
      </Panel>,
    );
    expect(screen.getByRole("region", { name: "Liste" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Offene (2)" })).toBeTruthy();
  });
});

describe("EmptyState", () => {
  it("shows its text without an alert", () => {
    render(<EmptyState>Keine Runs.</EmptyState>);
    expect(screen.getByText("Keine Runs.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("ErrorState", () => {
  it("announces the message and offers no retry by itself", () => {
    render(<ErrorState>Kaputt</ErrorState>);
    expect(screen.getByRole("alert").textContent).toBe("Kaputt");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("asks again when it can", () => {
    const retry = vi.fn();
    render(<ErrorState onRetry={retry}>Kaputt</ErrorState>);
    fireEvent.click(screen.getByRole("button", { name: "Erneut laden" }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("stays in the line when asked to", () => {
    render(<ErrorState inline>Kaputt</ErrorState>);
    expect(screen.getByRole("alert").tagName).toBe("SPAN");
  });
});

describe("DataTable", () => {
  it("renders column headings, a filter row and the body", () => {
    render(
      <DataTable
        aria-label="Zahlen"
        columns={["Eins", "Zwei"]}
        filters={
          <tr>
            <th>Filter</th>
          </tr>
        }
      >
        <tbody>
          <tr>
            <td>1</td>
          </tr>
        </tbody>
      </DataTable>,
    );
    expect(screen.getByRole("table", { name: "Zahlen" })).toBeTruthy();
    const headings = screen.getAllByRole("columnheader");
    expect(headings.map((h) => h.textContent)).toEqual([
      "Eins",
      "Zwei",
      "Filter",
    ]);
    expect(screen.getByRole("cell", { name: "1" })).toBeTruthy();
  });
});
