import { useState } from "react";
import { getRun, sendCommand } from "../api";
import type { Simulation } from "../simulation";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";

type Form = {
  parameters: string;
  seed: string;
  precision: string;
  tolerance: string;
  reason: string;
};

type State =
  | { kind: "idle" | "sending" | "sent" }
  | { kind: "failed"; message: string };

const PRECISIONS = ["float32", "float64"];

const isObject = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

/**
 * The fields of `form` that differ from the settings of `simulation`, as the `changes` of
 * `experiment.change_parameters`, or the reason why the form cannot be sent.
 */
export function changesOf(
  simulation: Simulation,
  form: Form,
): { changes: Record<string, unknown> } | { error: string } {
  const settings = simulation.settings;
  if (settings === null) return { error: "Einstellungen nicht erfasst." };
  const changes: Record<string, unknown> = {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(form.parameters);
  } catch {
    return { error: "Parameter sind kein gültiges JSON." };
  }
  if (!isObject(parsed))
    return { error: "Parameter müssen ein JSON-Objekt sein." };
  const parameters = Object.fromEntries(
    Object.entries(parsed).filter(
      ([key, value]) =>
        JSON.stringify(value) !== JSON.stringify(settings.parameters[key]),
    ),
  );
  if (Object.keys(parameters).length > 0) changes.parameters = parameters;
  if (form.seed.trim() !== "") {
    const seed = Number(form.seed);
    if (!Number.isInteger(seed)) return { error: "Seed muss ganzzahlig sein." };
    if (seed !== settings.seed) changes.seed = seed;
  }
  if (form.precision !== "" && form.precision !== settings.precision)
    changes.precision = form.precision;
  if (form.tolerance.trim() !== "") {
    const tolerance = Number(form.tolerance);
    if (!Number.isFinite(tolerance) || tolerance < 0)
      return { error: "Toleranz muss eine Zahl ab 0 sein." };
    if (tolerance !== settings.tolerance) changes.tolerance = tolerance;
  }
  return Object.keys(changes).length === 0
    ? { error: "Keine Änderung gegenüber dieser Version." }
    : { changes };
}

/**
 * "Parameter ändern" for one simulation (UI §10.1, §11.2; F-20.18). Sends
 * `experiment.change_parameters` with the current `state_version`. The new version appears only
 * with the events the backend writes after the acknowledgement (UI §10.2); this one stays.
 */
export function ExperimentChange({
  simulation,
  fetchFn = fetch,
}: {
  simulation: Simulation;
  fetchFn?: typeof fetch;
}) {
  const settings = simulation.settings;
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<State>({ kind: "idle" });
  const [form, setForm] = useState<Form>({
    parameters: JSON.stringify(settings?.parameters ?? {}, null, 2),
    seed: settings?.seed?.toString() ?? "",
    precision: settings?.precision ?? "",
    tolerance: settings?.tolerance?.toString() ?? "",
    reason: "",
  });
  const set = (key: keyof Form) => (value: string) => {
    setForm({ ...form, [key]: value });
    if (state.kind !== "sending") setState({ kind: "idle" });
  };
  const submit = async () => {
    const result = changesOf(simulation, form);
    if ("error" in result) {
      setState({ kind: "failed", message: result.error });
      return;
    }
    const reason = form.reason.trim();
    setState({ kind: "sending" });
    try {
      const { state_version } = await getRun(simulation.runId, fetchFn);
      await sendCommand(
        simulation.runId,
        "experiment.change_parameters",
        state_version,
        {
          simulation_run_id: simulation.id,
          changes: result.changes,
          ...(reason === "" ? {} : { reason }),
        },
        fetchFn,
      );
      setState({ kind: "sent" });
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  return (
    <section aria-label="Parameter ändern">
      <Button aria-expanded={open} onClick={() => setOpen(!open)}>
        Parameter ändern
      </Button>
      {open && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <p className="inspector-source">
            Das Backend startet einen neuen Lauf als nächste Version. Diese
            Version und ihre Ergebnisse bleiben unverändert.
          </p>
          <Field label="Parameter (JSON, nur geänderte Schlüssel wirken)">
            <textarea
              value={form.parameters}
              onChange={(e) => set("parameters")(e.target.value)}
            />
          </Field>
          <Field label="Seed">
            <input
              type="text"
              inputMode="numeric"
              value={form.seed}
              onChange={(e) => set("seed")(e.target.value)}
            />
          </Field>
          <Field label="Präzision">
            <select
              value={form.precision}
              onChange={(e) => set("precision")(e.target.value)}
            >
              {PRECISIONS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Toleranz">
            <input
              type="text"
              inputMode="decimal"
              value={form.tolerance}
              onChange={(e) => set("tolerance")(e.target.value)}
            />
          </Field>
          <Field label="Begründung (optional)">
            <input
              type="text"
              value={form.reason}
              onChange={(e) => set("reason")(e.target.value)}
            />
          </Field>
          <Button type="submit" disabled={state.kind === "sending"}>
            Neue Version anfordern
          </Button>
          {state.kind === "sending" && <span> Warte auf Bestätigung …</span>}
          {state.kind === "sent" && (
            <span role="status">
              {" "}
              Neue Version angefordert, sie erscheint mit den Ergebnissen des
              Laufs.
            </span>
          )}
          {state.kind === "failed" && (
            <ErrorState inline> {state.message}</ErrorState>
          )}
        </form>
      )}
    </section>
  );
}
