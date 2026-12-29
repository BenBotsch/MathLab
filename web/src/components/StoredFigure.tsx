import { getArtifactText } from "../api";
import { errorText } from "../errorText";
import { saveFile } from "../saveFile";
import { useActiveTheme } from "../theme/useActiveTheme";
import { useLoad } from "../useLoad";
import type { FigureRefs } from "../visualization";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";

const SVG = "image/svg+xml";

/**
 * The drawing stored with a plot (F-21.18), in the variant of the active theme, with a download
 * (F-21.23). The server sends artifacts without their media type, so the view states it. The SVG
 * is shown as an image and not inserted into the page: an image runs no scripts.
 */
export function StoredFigure({
  figure,
  id,
  title,
  fetchFn,
}: {
  figure: FigureRefs;
  id: string;
  title: string;
  fetchFn: typeof fetch;
}) {
  const theme = useActiveTheme();
  const ref = figure[theme];
  const { data, error, reload } = useLoad(
    (f) => getArtifactText(ref, f),
    fetchFn,
    ref,
  );
  if (data === undefined)
    return error === undefined ? (
      <p>Lade Abbildung …</p>
    ) : (
      <ErrorState onRetry={reload}>
        Abbildung nicht ladbar: {errorText(error)}
      </ErrorState>
    );
  return (
    <div className="viz-stored">
      <img
        src={`data:${SVG};charset=utf-8,${encodeURIComponent(data)}`}
        alt={`Gespeicherte Abbildung: ${title}`}
      />
      <Button
        onClick={() =>
          saveFile(
            new Blob([data], { type: SVG }),
            `visualization-${id}-${theme}.svg`,
          )
        }
      >
        SVG herunterladen
      </Button>
    </div>
  );
}
