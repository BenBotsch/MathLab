import { useState, type FormEvent } from "react";
import { sendCommand, type RunLimits } from "../api";
import { confirmationText } from "../confirmation";
import { ConfirmDialog } from "./ConfirmDialog";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";

/** Limits the form changes, mapped to the `run.budget` fields of the Control API (F-20.02). */
const FIELDS = [
  ["max_model_calls", "model_calls", "Modellaufrufe"],
  ["max_runtime_seconds", "runtime_seconds", "Laufzeit (s)"],
] as const;

type Limits = Record<(typeof FIELDS)[number][0], number>;

/**
 * Budget change of a run (UI §18.3; F-20.12). It sends `run.budget` with the changed limits only.
 * An increase to twice the current limit or more is sent after the confirmation of F-20.09. The
 * shown limits come from the server: after the acknowledgement `onChanged` reloads the run, so a
 * new value appears only once the backend has accepted it (UI §10.2). A rejection, e.g. above the
 * quota, shows the server's reason.
 */
export function BudgetControl({
  runId,
  limits,
  stateVersion,
  disabled,
  fetchFn = fetch,
  onChanged,
}: {
  runId: string;
  limits: RunLimits;
  stateVersion: number;
  disabled: boolean;
  fetchFn?: typeof fetch;
  onChanged: () => Promise<void> | void;
}) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<{
    text: string;
    changes: Partial<Limits>;
  } | null>(null);

  /** Fields whose entered value differs from the current limit, or `null` if one is invalid. */
  function changes(): Partial<Limits> | null {
    const result: Partial<Limits> = {};
    for (const [field, current] of FIELDS) {
      const text = draft[field]?.trim() ?? "";
      if (text === "") continue;
      const value = Number(text);
      if (!Number.isInteger(value) || value < 0) return null;
      if (value !== limits[current]) result[field] = value;
    }
    return result;
  }

  const pending = changes();
  const empty = pending === null || Object.keys(pending).length === 0;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (disabled || pending === null || empty) return;
    for (const [field, current] of FIELDS) {
      const requested = pending[field];
      if (requested === undefined) continue;
      const text = confirmationText({
        kind: "budget",
        current: limits[current],
        requested,
      });
      if (text !== null) {
        setConfirming({ text, changes: pending });
        return;
      }
    }
    void send(pending);
  }

  async function send(changed: Partial<Limits>) {
    setConfirming(null);
    if (disabled) return;
    setSending(true);
    setError(null);
    try {
      const trimmed = reason.trim();
      await sendCommand(
        runId,
        "run.budget",
        stateVersion,
        trimmed === ""
          ? { limits: changed }
          : { limits: changed, reason: trimmed },
        fetchFn,
      );
      setDraft({});
      setReason("");
      await onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="run-budget" aria-label="Budget ändern" onSubmit={submit}>
      {FIELDS.map(([field, current, label]) => (
        <Field key={field} label={<>{label}</>}>
          <input
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            placeholder={String(limits[current])}
            value={draft[field] ?? ""}
            disabled={disabled || sending}
            onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
          />
        </Field>
      ))}
      <Field label="Begründung">
        <input
          type="text"
          value={reason}
          disabled={disabled || sending}
          onChange={(e) => setReason(e.target.value)}
        />
      </Field>
      <Button type="submit" disabled={disabled || sending || empty}>
        Budget ändern
      </Button>
      {sending && <span>Warte auf Bestätigung …</span>}
      {pending === null && <span role="status">Nur ganze Zahlen ab 0.</span>}
      {error && <ErrorState>{error}</ErrorState>}
      {confirming && (
        <ConfirmDialog
          text={confirming.text}
          confirmLabel="Budget erhöhen"
          onConfirm={() => void send(confirming.changes)}
          onCancel={() => setConfirming(null)}
        />
      )}
    </form>
  );
}
