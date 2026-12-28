// Separate client state kinds of the research shell (UI §15.3, F-15.09).
//
// The client keeps five kinds of state apart, each in its own slice:
//
// 1. Server state: what the API returned (run details). Replaced only by server answers.
// 2. Event projection: the run reconstructed from its stored events. Changed only by envelopes
//    the server delivered, in sequence order. Verification statuses live only here and are
//    derived from `proof.step.*` events; the checker sets them on the server (glossary).
// 3. View state: selection, zoom, filters, panel widths.
// 4. Interaction state: open dialog and commands awaiting confirmation.
// 5. Replay state: historical sequence and snapshot version.
//
// Every action belongs to exactly one slice and `reduce` changes only that slice. View,
// interaction and replay actions therefore cannot produce a verification status, and no slice
// besides the projection has a field for one. A client restart loses nothing completed: the
// projection is rebuilt from `GET /runs/{id}/events` (`loadProjection`) and the live stream
// continues after its last sequence.

import { revokedResults, withdraw } from "./revocation";
import { DEFAULT_LAB_TAB, type LabTab } from "./labTabs";
import { DEFAULT_RUN_TAB, type RunTab } from "./runTabs";
import {
  createContext,
  createElement,
  useContext,
  useReducer,
  type Dispatch,
  type ReactNode,
} from "react";
import type { DetailLevel } from "./detailLevel";
import {
  listEvents,
  EVENTS_PAGE,
  type CommandType,
  type EventEnvelope,
  type RunDetail,
  type RunSummary,
  type VerificationStatus,
} from "./api";

export interface ServerState {
  readonly runs: Readonly<Record<string, RunDetail>>;
  /** Last error of `GET /runs/{id}` per run; cleared by the next successful answer. */
  readonly runErrors: Readonly<Record<string, string>>;
  /** Result of `GET /runs`; `null` until the first answer. */
  readonly runList: readonly RunSummary[] | null;
  readonly runListError: string | null;
}

export interface EventProjection {
  readonly runId: string | null;
  /** Highest sequence applied; events arrive without gaps, so it equals `events.length`. */
  readonly lastSequence: number;
  readonly events: readonly EventEnvelope[];
  /** Verification status per proof step, derived from `proof.step.*` events only. */
  readonly steps: Readonly<Record<string, VerificationStatus>>;
  /** Set when an envelope skipped sequences; the gap is read again from the server. */
  readonly gapAfter: number | null;
}

export interface ViewState {
  readonly selectedRunId: string | null;
  readonly runTab: RunTab;
  readonly labTab: LabTab;
  /** Proof node selected in any view; every open view marks it (F-16.06). */
  readonly selectedNodeId: string | null;
  readonly zoom: number;
  /** Adaptive detail level (F-15.08); changing it keeps selection and filters. */
  readonly detailLevel: DetailLevel;
  readonly filters: readonly string[];
  /** Runs marked for the proof comparison (F-17.11). */
  readonly comparedRunIds: readonly string[];
  readonly panelWidths: Readonly<Record<string, number>>;
}

export interface PendingCommand {
  readonly runId: string;
  readonly type: CommandType;
}

export interface InteractionState {
  readonly openDialog: string | null;
  readonly pendingCommand: PendingCommand | null;
}

export interface ReplayState {
  /** `null` follows the live run; a number shows the state at that sequence. */
  readonly atSequence: number | null;
  readonly snapshotVersion: number | null;
}

export interface ClientState {
  readonly server: ServerState;
  readonly projection: EventProjection;
  readonly view: ViewState;
  readonly interaction: InteractionState;
  readonly replay: ReplayState;
}

export type ServerAction =
  | { kind: "server/run-loaded"; detail: RunDetail }
  | { kind: "server/run-failed"; runId: string; message: string }
  | { kind: "server/runs-loaded"; runs: readonly RunSummary[] }
  | { kind: "server/runs-failed"; message: string };
export type ProjectionAction =
  | { kind: "projection/reset"; runId: string }
  | { kind: "projection/events"; events: readonly EventEnvelope[] };
export type ViewAction =
  | { kind: "view/select-run"; runId: string | null }
  | { kind: "view/select-node"; nodeId: string | null }
  | { kind: "view/run-tab"; tab: RunTab }
  | { kind: "view/lab-tab"; tab: LabTab }
  | { kind: "view/zoom"; zoom: number }
  | { kind: "view/detail-level"; level: DetailLevel }
  | { kind: "view/filters"; filters: readonly string[] }
  | { kind: "view/toggle-compared"; runId: string }
  | { kind: "view/panel-width"; panel: string; width: number };
export type InteractionAction =
  | { kind: "interaction/open-dialog"; dialog: string }
  | { kind: "interaction/close-dialog" }
  | { kind: "interaction/request-command"; command: PendingCommand }
  | { kind: "interaction/settle-command" };
export type ReplayAction =
  | { kind: "replay/seek"; sequence: number; snapshotVersion?: number | null }
  | { kind: "replay/live" };

export type ClientAction =
  | ServerAction
  | ProjectionAction
  | ViewAction
  | InteractionAction
  | ReplayAction;

export const emptyProjection = (
  runId: string | null = null,
): EventProjection => ({
  runId,
  lastSequence: 0,
  events: [],
  steps: {},
  gapAfter: null,
});

export const initialState: ClientState = {
  server: { runs: {}, runErrors: {}, runList: null, runListError: null },
  projection: emptyProjection(),
  view: {
    selectedRunId: null,
    selectedNodeId: null,
    runTab: DEFAULT_RUN_TAB,
    labTab: DEFAULT_LAB_TAB,
    zoom: 1,
    detailLevel: "explore",
    filters: [],
    comparedRunIds: [],
    panelWidths: {},
  },
  interaction: { openDialog: null, pendingCommand: null },
  replay: { atSequence: null, snapshotVersion: null },
};

const STEP_STATUS: Readonly<Record<string, VerificationStatus>> = {
  "proof.step.proposed": "OPEN",
  "proof.step.verified": "VERIFIED",
  "proof.step.rejected": "REJECTED",
};

function stepStatus(
  steps: Readonly<Record<string, VerificationStatus>>,
  event: EventEnvelope,
): Readonly<Record<string, VerificationStatus>> {
  const status = STEP_STATUS[event.type];
  const stepId = event.payload["step_id"];
  // A proposal never downgrades a step the checker already decided.
  if (
    status === undefined ||
    typeof stepId !== "string" ||
    (status === "OPEN" && steps[stepId] !== undefined)
  )
    return steps;
  return { ...steps, [stepId]: status };
}

/**
 * Apply server envelopes in order. Envelopes of another run and already applied sequences are
 * ignored, so a reconnect that repeats events changes nothing; a skipped sequence stops the
 * projection at the gap until the missing events are read.
 */
export function project(
  projection: EventProjection,
  events: readonly EventEnvelope[],
): EventProjection {
  let { lastSequence, steps, gapAfter } = projection;
  const applied: EventEnvelope[] = [];
  for (const event of events) {
    if (event.run_id !== projection.runId || event.sequence <= lastSequence)
      continue;
    if (event.sequence !== lastSequence + 1) {
      gapAfter = lastSequence;
      break;
    }
    applied.push(event);
    lastSequence = event.sequence;
    gapAfter = null;
    steps = stepStatus(steps, event);
  }
  if (applied.length === 0 && gapAfter === projection.gapAfter)
    return projection;
  let all = [...projection.events, ...applied];
  // A withdrawal rewrites verdicts that were applied before it arrived (F-04.29).
  const revoked = revokedResults(all);
  if (revoked.size > 0) {
    all = withdraw(all, revoked);
    steps = all.reduce(stepStatus, {});
  }
  return {
    runId: projection.runId,
    lastSequence,
    events: all,
    steps,
    gapAfter,
  };
}

export function reduce(state: ClientState, action: ClientAction): ClientState {
  switch (action.kind) {
    case "server/run-loaded": {
      const { [action.detail.run_id]: _cleared, ...runErrors } =
        state.server.runErrors;
      return {
        ...state,
        server: {
          ...state.server,
          runs: { ...state.server.runs, [action.detail.run_id]: action.detail },
          runErrors,
        },
      };
    }
    case "server/run-failed":
      return {
        ...state,
        server: {
          ...state.server,
          runErrors: {
            ...state.server.runErrors,
            [action.runId]: action.message,
          },
        },
      };
    case "server/runs-loaded":
      return {
        ...state,
        server: { ...state.server, runList: action.runs, runListError: null },
      };
    case "server/runs-failed":
      return {
        ...state,
        server: { ...state.server, runListError: action.message },
      };
    case "projection/reset":
      return { ...state, projection: emptyProjection(action.runId) };
    case "projection/events": {
      const projection = project(state.projection, action.events);
      return projection === state.projection ? state : { ...state, projection };
    }
    case "view/select-run":
      // A node id and a replay point belong to one run, so another run drops both.
      return action.runId === state.view.selectedRunId
        ? state
        : {
            ...state,
            replay: { atSequence: null, snapshotVersion: null },
            view: {
              ...state.view,
              selectedRunId: action.runId,
              selectedNodeId: null,
            },
          };
    case "view/select-node":
      return {
        ...state,
        view: { ...state.view, selectedNodeId: action.nodeId },
      };
    case "view/run-tab":
      return { ...state, view: { ...state.view, runTab: action.tab } };
    case "view/lab-tab":
      return { ...state, view: { ...state.view, labTab: action.tab } };
    case "view/zoom":
      return { ...state, view: { ...state.view, zoom: action.zoom } };
    case "view/detail-level":
      return { ...state, view: { ...state.view, detailLevel: action.level } };
    case "view/filters":
      return { ...state, view: { ...state.view, filters: action.filters } };
    case "view/toggle-compared": {
      const ids = state.view.comparedRunIds;
      return {
        ...state,
        view: {
          ...state.view,
          comparedRunIds: ids.includes(action.runId)
            ? ids.filter((id) => id !== action.runId)
            : [...ids, action.runId],
        },
      };
    }
    case "view/panel-width":
      return {
        ...state,
        view: {
          ...state.view,
          panelWidths: {
            ...state.view.panelWidths,
            [action.panel]: action.width,
          },
        },
      };
    case "interaction/open-dialog":
      return {
        ...state,
        interaction: { ...state.interaction, openDialog: action.dialog },
      };
    case "interaction/close-dialog":
      return {
        ...state,
        interaction: { ...state.interaction, openDialog: null },
      };
    case "interaction/request-command":
      return {
        ...state,
        interaction: { ...state.interaction, pendingCommand: action.command },
      };
    case "interaction/settle-command":
      return {
        ...state,
        interaction: { ...state.interaction, pendingCommand: null },
      };
    case "replay/seek":
      return {
        ...state,
        replay: {
          atSequence: action.sequence,
          snapshotVersion: action.snapshotVersion ?? null,
        },
      };
    case "replay/live":
      return { ...state, replay: { atSequence: null, snapshotVersion: null } };
    default:
      // Unknown actions, e.g. from an outdated client, change nothing.
      return state;
  }
}

/**
 * Rebuild the projection of a run from the server's stored events, page by page. A restarted
 * client calls this and then follows the stream after `lastSequence`, so no completed event
 * is lost.
 */
export async function loadProjection(
  runId: string,
  fetchFn: typeof fetch = fetch,
  pageSize = EVENTS_PAGE,
): Promise<EventProjection> {
  let projection = emptyProjection(runId);
  for (;;) {
    const page = await listEvents(
      runId,
      projection.lastSequence,
      fetchFn,
      pageSize,
    );
    const next = project(projection, page);
    if (next.lastSequence === projection.lastSequence) return next;
    projection = next;
    if (page.length < pageSize) return projection;
  }
}

export interface ClientStore {
  readonly state: ClientState;
  readonly dispatch: Dispatch<ClientAction>;
}

const StoreContext = createContext<ClientStore | null>(null);

/** Holds the client state of the shell; every component below reads and changes it (F-15.15). */
export function ClientStateProvider({
  children,
  initial = initialState,
}: {
  children: ReactNode;
  initial?: ClientState;
}) {
  const [state, dispatch] = useReducer(reduce, initial);
  return createElement(
    StoreContext.Provider,
    { value: { state, dispatch } },
    children,
  );
}

/**
 * The shell's store. A component rendered on its own, e.g. in a test, gets a private store with
 * the same reducer, so its data still lives in the state layer and never in component state.
 */
export function useClientStore(): ClientStore {
  const shared = useContext(StoreContext);
  const [state, dispatch] = useReducer(reduce, initialState);
  return shared ?? { state, dispatch };
}
