import type { LiveOccupancy, TableLayout, ZoneLayout } from "./api";

const STATUS_FILL: Record<string, string> = {
  occupied: "rgba(94, 207, 151, 0.28)",
  vacant: "rgba(125, 143, 134, 0.22)",
  cleaning_candidate: "rgba(224, 163, 90, 0.28)",
  unknown: "rgba(255, 255, 255, 0.06)",
};

const STATUS_STROKE: Record<string, string> = {
  occupied: "#5ecf97",
  vacant: "#8a9b92",
  cleaning_candidate: "#e0a35a",
  unknown: "#6d7c74",
};

type Props = {
  layout: TableLayout | null;
  occupancy: LiveOccupancy | null;
  selectedId?: string | null;
  onSelect?: (tableId: string) => void;
};

function zonesFromLayout(layout: TableLayout): ZoneLayout[] {
  if (layout.zones?.length) return layout.zones;
  return layout.tables ?? [];
}

export function FloorPlan({ layout, occupancy, selectedId, onSelect }: Props) {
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
        <defs>
          <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
            <path
              d="M 40 0 L 0 0 0 40"
              fill="none"
              stroke="rgba(255,255,255,0.04)"
              strokeWidth="1"
            />
          </pattern>
        </defs>
        <rect x="0" y="0" width={w} height={h} fill="#121a16" />
        <rect x="0" y="0" width={w} height={h} fill="url(#grid)" />
        {zones.map((t) => {
          const state = byId.get(t.id);
          const status = state?.status ?? "unknown";
          const ztype = state?.zone_type ?? t.zone_type ?? "table";
          const dashed = ztype !== "table";
          const selected = selectedId === t.id;
          const points = t.polygon.map(([x, y]) => `${x * w},${y * h}`).join(" ");
          const cx =
            (t.polygon.reduce((s, p) => s + p[0], 0) / t.polygon.length) * w;
          const cy =
            (t.polygon.reduce((s, p) => s + p[1], 0) / t.polygon.length) * h;
          return (
            <g
              key={t.id}
              className={selected ? "table-group selected" : "table-group"}
              onClick={() => onSelect?.(t.id)}
              role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              onKeyDown={(e) => {
                if (!onSelect) return;
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect(t.id);
                }
              }}
            >
              <polygon
                className="table-poly"
                points={points}
                fill={STATUS_FILL[status] ?? STATUS_FILL.unknown}
                stroke={selected ? "#d4a35c" : STATUS_STROKE[status] ?? STATUS_STROKE.unknown}
                strokeWidth={selected ? 4.5 : dashed ? 1.5 : 2.5}
                strokeDasharray={dashed ? "7 5" : undefined}
                opacity={dashed ? 0.8 : 1}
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
