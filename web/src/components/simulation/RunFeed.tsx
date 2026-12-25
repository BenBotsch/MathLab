import { useEffect } from "react";
import { useRunEvents, type RunEvents } from "../../useRunEvents";

/** Follows one run and hands its events up, so that two runs can be compared. */
export function RunFeed({
  runId,
  fetchFn,
  onChange,
}: {
  runId: string;
  fetchFn: typeof fetch;
  onChange: (runId: string, state: RunEvents) => void;
}) {
  const state = useRunEvents(runId, fetchFn);
  useEffect(() => onChange(runId, state), [runId, state, onChange]);
  return null;
}
