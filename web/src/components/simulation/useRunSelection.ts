import { useCallback, useMemo, useState } from "react";
import { listRuns, type RunStatus } from "../../api";
import { simulationsOf } from "../../simulation";
import { calculationsOf } from "../../symbolic";
import type { RunEvents } from "../../useRunEvents";
import { useLoad } from "../../useLoad";

/** The chosen run, the one compared with it, and what their event feeds hold. */
export function useRunSelection(
  fetchFn: typeof fetch,
  initialRunId: string | null,
) {
  const runList = useLoad(listRuns, fetchFn, "");
  const runs = useMemo(
    () => runList.data?.runs.map(({ run_id }) => run_id),
    [runList.data],
  );
  const statuses: Readonly<Record<string, RunStatus>> = Object.fromEntries(
    runList.data?.runs.map((r) => [r.run_id, r.status]) ?? [],
  );
  const [chosenRun, setChosenRun] = useState(initialRunId);
  // Another run selected from outside, e.g. through the URL, replaces the choice (F-15.26).
  const [seenRun, setSeenRun] = useState(initialRunId);
  if (initialRunId !== seenRun) {
    setSeenRun(initialRunId);
    setChosenRun(initialRunId);
  }
  const [otherRun, setOtherRun] = useState("");
  const [feeds, setFeeds] = useState<Readonly<Record<string, RunEvents>>>({});
  const onChange = useCallback(
    (runId: string, state: RunEvents) =>
      setFeeds((all) => ({ ...all, [runId]: state })),
    [],
  );

  const runId =
    chosenRun !== null && runs?.includes(chosenRun) ? chosenRun : runs?.[0];
  const followed = useMemo(
    () =>
      runId === undefined
        ? []
        : otherRun !== "" && otherRun !== runId
          ? [runId, otherRun]
          : [runId],
    [runId, otherRun],
  );
  const { simulations, calculations } = useMemo(() => {
    const events = followed.map((id) => {
      const feed = feeds[id];
      return feed?.kind === "loaded" ? feed.events : [];
    });
    return {
      simulations: events.flatMap(simulationsOf),
      calculations: events.flatMap(calculationsOf),
    };
  }, [followed, feeds]);
  const failed = followed.filter((id) => feeds[id]?.kind === "failed");
  const loading = followed.some(
    (id) => (feeds[id]?.kind ?? "loading") === "loading",
  );
  return {
    runList,
    runs,
    statuses,
    runId,
    setChosenRun,
    setOtherRun,
    onChange,
    followed,
    simulations,
    calculations,
    failed,
    loading,
  };
}
