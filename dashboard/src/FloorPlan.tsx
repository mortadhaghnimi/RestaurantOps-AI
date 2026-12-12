import type { LiveOccupancy, TableLayout, ZoneLayout } from "./api";

const STATUS_FILL: Record<string, string> = {
  occupied: "#b7dfd0",
  vacant: "#d9e2ea",
  cleaning_candidate: "#f0d9a8",
  unknown: "#e4e8ed",
};

const STATUS_STROKE: Record<string, string> = {
  occupied: "#0f6e56",
  vacant: "#6b7c8f",
  cleaning_candidate: "#9a5b00",
  unknown: "#8a94a1",
};

type Props = {
  layout: TableLayout | null;
  occupancy: LiveOccupancy | null;
};

function zonesFromLayout(layout: TableLayout): ZoneLayout[] {
  if (layout.zones?.length) return layout.zones;
  return layout.tables ?? [];
}

export function FloorPlan({ layout, occupancy }: Props) {
  if (!layout) {
    return <div className="muted">Loading floor plan…</div>;
  }
  const w = layout.floor_plan.image_width || 1280;
  const h = layout.floor_plan.image_height || 720;
  const byId = new Map(occupancy?.tables.map((t) => [t.table_id, t]) ?? []);
  const zones = zonesFromLayout(layout);

  return (
    <div className="floor" aria-label="Interactive table status map">
      <svg viewBox={`0 0 ${w} ${h}`} role="img">
        <rect x="0" y="0" width={w} height={h} fill="#eef3f7" />
        {zones.map((t) => {
          const state = byId.get(t.id);
          const status = state?.status ?? "unknown";
          const ztype = state?.zone_type ?? t.zone_type ?? "table";
          const dashed = ztype !== "table";
          const points = t.polygon.map(([x, y]) => `${x * w},${y * h}`).join(" ");
          const cx =
            (t.polygon.reduce((s, p) => s + p[0], 0) / t.polygon.length) * w;
          const cy =
            (t.polygon.reduce((s, p) => s + p[1], 0) / t.polygon.length) * h;
          return (
            <g key={t.id}>
              <polygon
                className="table-poly"
                points={points}
                fill={STATUS_FILL[status] ?? STATUS_FILL.unknown}
                stroke={STATUS_STROKE[status] ?? STATUS_STROKE.unknown}
                strokeWidth={dashed ? 2 : 3}
                strokeDasharray={dashed ? "6 4" : undefined}
                opacity={dashed ? 0.75 : 1}
              />
              <text className="table-label" x={cx} y={cy - 6} textAnchor="middle">
                {t.label}
              </text>
              <text className="table-meta" x={cx} y={cy + 14} textAnchor="middle">
                {ztype !== "table" ? `${ztype} · ` : ""}
                {status.replace("_", " ")}
                {state ? ` · ${state.occupant_count}` : ""}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
