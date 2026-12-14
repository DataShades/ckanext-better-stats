export const VIZ = {
    CHART: "chart",
    TABLE: "table",
    CARD: "card",
    PROGRESS: "progress",
    STAT: "stat",
} as const;

// Visualization ids are open-ended: the built-ins plus any type an
// extension registers a renderer for. Hence a plain string rather than a union
// of the built-ins.
export type VizType = string;
