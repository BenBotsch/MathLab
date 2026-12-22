import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { onNotice, type NoticeInput } from "../notices";
import { onStreamHealth, streamLost } from "../runStream";

/** How long a success message stays. Errors stay until the user closes them. */
export const SUCCESS_MS = 5000;
const SHOWN = 4;
/** A closed error that keeps repeating stays closed this long. */
export const MUTE_MS = 30_000;

/** At most `SHOWN` messages; successes give way first, so that no unread error gets lost. */
function capped(all: Notice[]): Notice[] {
  while (all.length > SHOWN) {
    const success = all.findIndex((n) => n.kind === "success");
    all.splice(Math.max(success, 0), 1);
  }
  return all;
}

type Notice = NoticeInput & { readonly id: number };

let nextId = 0;

/** Messages of the shell (F-15.29): results of actions, failed loads and a lost event stream. */
export function Notices({ onReload }: { onReload: () => void }) {
  const [notices, setNotices] = useState<readonly Notice[]>([]);
  const lost = useSyncExternalStore(onStreamHealth, streamLost);
  // Error texts the user has closed, with the time of closing.
  const muted = useRef(new Map<string, number>());
  const remove = useCallback(
    (id: number) => setNotices((all) => all.filter((n) => n.id !== id)),
    [],
  );
  const close = (notice: Notice) => {
    if (notice.kind === "error") muted.current.set(notice.text, Date.now());
    remove(notice.id);
  };

  useEffect(() => {
    const timers = new Set<ReturnType<typeof setTimeout>>();
    const stop = onNotice((notice) => {
      const since = muted.current.get(notice.text);
      if (since !== undefined && Date.now() - since < MUTE_MS) return;
      const id = ++nextId;
      setNotices((all) => {
        // A repeated failure, e.g. of a retried load, stays as it is: replacing it would
        // announce it again every time.
        const same = all.some((n) => n.text === notice.text);
        if (same && notice.kind === "error") return all;
        return capped([
          ...all.filter((n) => n.text !== notice.text),
          { ...notice, id },
        ]);
      });
      if (notice.kind === "success") {
        const timer = setTimeout(() => {
          timers.delete(timer);
          remove(id);
        }, SUCCESS_MS);
        timers.add(timer);
      }
    });
    return () => {
      stop();
      timers.forEach(clearTimeout);
    };
  }, [remove]);

  return (
    <div className="notices" aria-live="polite">
      {lost && (
        <p className="notice" data-kind="error">
          Verbindung zum Ereignisstrom unterbrochen. Neuer Versuch läuft …
        </p>
      )}
      {notices.map((notice) => (
        <p key={notice.id} className="notice" data-kind={notice.kind}>
          <span>
            {notice.text}
            {notice.traceId && ` (Trace-ID ${notice.traceId})`}
          </span>
          {notice.retry && (
            <button
              type="button"
              onClick={() => {
                setNotices((all) => all.filter((n) => !n.retry));
                onReload();
              }}
            >
              Neu laden
            </button>
          )}
          <button
            type="button"
            aria-label="Meldung schließen"
            onClick={() => close(notice)}
          >
            ×
          </button>
        </p>
      ))}
    </div>
  );
}
