import type { Simulation } from "../../simulation";

export const MISSING = "nicht erfasst";

const EXPERIMENT_LABEL: Record<string, string> = {
  sample: "Zufällige Stichprobe",
  real_root_count: "Anzahl reeller Nullstellen",
  scan: "Abtastung auf einem Gitter",
  series: "Partialsummen",
};

export const nameOf = ({ id, settings, version }: Simulation): string =>
  settings === null
    ? `Simulation ${id}`
    : `${EXPERIMENT_LABEL[settings.experiment] ?? settings.experiment}, Seed ${settings.seed ?? MISSING}${version !== null && version > 1 ? `, Version ${version}` : ""}`;
