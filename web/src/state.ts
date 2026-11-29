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

import {
  listEvents,
  EVENTS_PAGE,
  type CommandType,
  type EventEnvelope,
  type RunDetail,
  type VerificationStatus,
} from "./api";

export interface ServerState {
  readonly runs: Readonly<Record<string, RunDetail>>;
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
  /** Proof node selected in any view; every open view marks it (F-16.06). */
  readonly selectedNodeId: string | null;
  readonly zoom: number;
  readonly filters: readonly string[];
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

export type ServerAction = { kind: "server/run-loaded"; detail: RunDetail };
export type ProjectionAction =
  | { kind: "projection/reset"; runId: string }
  | { kind: "projection/events"; events: readonly EventEnvelope[] };
export type ViewAction =
  | { kind: "view/select-run"; runId: string | null }
  | { kind: "view/select-node"; nodeId: string | null }
  | { kind: "view/zoom"; zoom: number }
  | { kind: "view/filters"; filters: readonly string[] }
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
  server: { runs: {} },
  projection: emptyProjection(),
  view: {
    selectedRunId: null,
    selectedNodeId: null,
    zoom: 1,
    filters: [],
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
    const status = STEP_STATUS[event.type];
    const stepId = event.payload["step_id"];
    if (status !== undefined && typeof stepId === "string") {
      // A proposal never downgrades a step the checker already decided.
      if (status !== "OPEN" || steps[stepId] === undefined) {
        steps = { ...steps, [stepId]: status };
      }
    }
  }
  if (applied.length === 0 && gapAfter === projection.gapAfter)
    return projection;
  return {
    runId: projection.runId,
    lastSequence,
    events: [...projection.events, ...applied],
    steps,
    gapAfter,
  };
}

export function reduce(state: ClientState, action: ClientAction): ClientState {
  switch (action.kind) {
    case "server/run-loaded":
      return {
        ...state,
        server: {
          runs: { ...state.server.runs, [action.detail.run_id]: action.detail },
        },
      };
    case "projection/reset":
      return { ...state, projection: emptyProjection(action.runId) };
    case "projection/events": {
      const projection = project(state.projection, action.events);
      return projection === state.projection ? state : { ...state, projection };
    }
    case "view/select-run":
      // A node id belongs to one run, so another run drops the node selection.
      return action.runId === state.view.selectedRunId
        ? state
        : {
            ...state,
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
    case "view/zoom":
      return { ...state, view: { ...state.view, zoom: action.zoom } };
    case "view/filters":
      return { ...state, view: { ...state.view, filters: action.filters } };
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
