import { DETAIL_LEVELS, type DetailLevel } from "../detailLevel";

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
        <button
          key={id}
          type="button"
          className="panel-toggle"
          // The navigation also has "Overview"; the label keeps both names unique.
          aria-label={`Detailtiefe ${label}`}
          aria-pressed={id === level}
          onClick={() => onChange(id)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
