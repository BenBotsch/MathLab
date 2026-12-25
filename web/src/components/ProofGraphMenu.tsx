import { useEffect, useRef, useState, type FormEvent } from "react";
import { getRun, sendCommand } from "../api";
import type { GraphNode } from "../proofGraph";
import {
  EXPLORATION_STRATEGY,
  menuCommand,
  nodeMenu,
  type DetailSection,
  type InvestigationForm,
  type MenuAction,
} from "../proofGraphMenu";
import { ConfirmDialog } from "./ConfirmDialog";
import { errorText } from "../errorText";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";

const EMPTY: InvestigationForm = {
  strategy: "",
  model_profile: "",
  max_runtime_seconds: "",
  reason: "",
};

const FORM_TITLE = {
  strategy: "Neue Strategie",
  exploration: "Neue Exploration",
  agent: "Agent zuweisen",
} as const;

/**
 * Context menu of one proof graph node (F-16.07). Priority entries send their command at once,
 * the investigation entries open a form and ask for confirmation, because they start a new
 * attempt that costs budget. Detail entries open the inspector section.
 */
export function ProofGraphMenu({
  node,
  runId,
  fetchFn = fetch,
  position = null,
  onOpenDetail,
  onClose,
}: {
  node: GraphNode;
  /** `null` in replay: then only the detail views are offered. */
  runId: string | null;
  fetchFn?: typeof fetch;
  position?: { readonly x: number; readonly y: number } | null;
  onOpenDetail?: ((nodeId: string, section: DetailSection) => void) | undefined;
  onClose: () => void;
}) {
  const [form, setForm] = useState<{
    action: Extract<MenuAction, { kind: "investigate" }>;
    fields: InvestigationForm;
  } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => first.current?.focus(), []);

  async function send(action: MenuAction, fields?: InvestigationForm) {
    const command = menuCommand(action, fields);
    if (runId === null || command === null) return;
    if (typeof command === "string") {
      setError(command);
      return;
    }
    setSending(true);
    setError(null);
    try {
      const { state_version } = await getRun(runId, fetchFn);
      await sendCommand(
        runId,
        command.type,
        state_version,
        command.parameters,
        fetchFn,
        crypto.randomUUID(),
        command.target,
      );
      setForm(null);
      setDone(
        command.type === "branch.prioritize"
          ? "Priorität geändert."
          : "Neuer Versuch angefordert.",
      );
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
      setConfirming(false);
    }
  }

  function choose(action: MenuAction) {
    setError(null);
    setDone(null);
    if (action.kind === "detail") {
      onOpenDetail?.(action.nodeId, action.section);
      onClose();
    } else if (action.kind === "prioritize") void send(action);
    else
      setForm({
        action,
        fields: {
          ...EMPTY,
          strategy: action.preset === "exploration" ? EXPLORATION_STRATEGY : "",
        },
      });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (form === null) return;
    const command = menuCommand(form.action, form.fields);
    if (typeof command === "string") setError(command);
    else setConfirming(true);
  }

  const entries = nodeMenu(node, runId !== null);
  const input = (name: keyof InvestigationForm, label: string) => (
    <Field key={name} label={<>{label}</>}>
      <input
        value={form?.fields[name] ?? ""}
        disabled={sending}
        onChange={(ev) =>
          form &&
          setForm({
            ...form,
            fields: { ...form.fields, [name]: ev.target.value },
          })
        }
      />
    </Field>
  );

  return (
    // The wrapper only catches the Escape keydown that bubbles up from the menu items; the
    // `menu` role lives on the inner list.
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions
    <div
      className="proof-graph-menu"
      style={
        position === null
          ? undefined
          : { position: "fixed", left: position.x, top: position.y }
      }
      onKeyDown={(e) => {
        if (e.key === "Escape" && !confirming) onClose();
      }}
    >
      <ul role="menu" aria-label={`Aktionen für ${node.label}`}>
        {entries.map((entry, i) => (
          <li key={entry.id} role="none">
            <Button
              role="menuitem"
              ref={i === 0 ? first : undefined}
              disabled={sending}
              onClick={() => choose(entry.action)}
            >
              {entry.label}
            </Button>
          </li>
        ))}
        <li role="none">
          <Button role="menuitem" onClick={onClose}>
            Schließen
          </Button>
        </li>
      </ul>
      {form !== null && (
        <form aria-label={FORM_TITLE[form.action.preset]} onSubmit={submit}>
          <h4>{FORM_TITLE[form.action.preset]}</h4>
          {input("strategy", "Strategie")}
          {input("model_profile", "Modellprofil")}
          {input("max_runtime_seconds", "Zeitbudget in Sekunden")}
          {input("reason", "Begründung (optional)")}
          <Button type="submit" disabled={sending}>
            Senden
          </Button>
        </form>
      )}
      {confirming && form !== null && (
        <ConfirmDialog
          text="Ein neuer verknüpfter Versuch verbraucht Budget. Der bestehende Zweig bleibt erhalten."
          confirmLabel="Versuch starten"
          onConfirm={() => void send(form.action, form.fields)}
          onCancel={() => setConfirming(false)}
        />
      )}
      {error && <ErrorState>{error}</ErrorState>}
      {done && <p role="status">{done}</p>}
    </div>
  );
}
