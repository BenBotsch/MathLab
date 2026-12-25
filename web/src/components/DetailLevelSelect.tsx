import { DETAIL_LEVELS, type DetailLevel } from "../detailLevel";
import { Button } from "./ui/Button";

/** Switch between Overview, Explore and Inspect (UI §14.3; F-15.08). */
export function DetailLevelSelect({
  level,
  onChange,
}: {
  level: DetailLevel;
  onChange: (level: DetailLevel) => void;
}) {
  return (
    <div className="detail-level" role="group" aria-label="Detailtiefe">
      {DETAIL_LEVELS.map(({ id, label }) => (
        <Button
          key={id}
          className="panel-toggle"
          // The navigation also has "Overview"; the label keeps both names unique.
          aria-label={`Detailtiefe ${label}`}
          aria-pressed={id === level}
          onClick={() => onChange(id)}
        >
          {label}
        </Button>
      ))}
    </div>
  );
}
