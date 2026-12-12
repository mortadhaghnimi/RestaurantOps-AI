const API_BASE = import.meta.env.VITE_API_BASE ?? "";
const API_KEY = import.meta.env.VITE_API_KEY ?? "";

function authHeaders(extra?: Record<string, string>): HeadersInit {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (API_KEY) {
    headers["X-API-Key"] = API_KEY;
  }
  return headers;
}

export type TableState = {
  table_id: string;
  label: string;
  capacity: number;
  status: string;
  occupant_count: number;
  track_ids: number[];
  occupied_since: number | null;
  vacant_since: number | null;
  last_turnover_seconds: number | null;
  evidence: string;
  notes: string;
  zone_type?: string;
  counts_for_occupancy?: boolean;
};

export type LiveOccupancy = {
  mode: "live" | "simulated" | "historical";
  timestamp: number | null;
  person_count: number;
  occupied_tables: number;
  vacant_tables: number;
  cleaning_candidates: number;
  occupancy_pct: number;
  table_count?: number;
  tables: TableState[];
  data_freshness: string;
};

export type EventItem = {
  id: number | null;
  event_type: string;
  timestamp: number;
  table_id: string | null;
  evidence: string;
  mode: string;
  payload: Record<string, unknown>;
};

export type AlertItem = {
  id: number;
  alert_type: string;
  severity: string;
  message: string;
  table_id: string | null;
  evidence: string;
  acknowledged: boolean;
  timestamp: number;
};

export type HourlyPoint = {
  hour: number;
  avg_occupancy_pct: number;
  samples: number;
};

export type TurnoverStat = {
  table_id: string;
  label: string;
  turnovers: number;
  avg_dwell_seconds: number | null;
  last_dwell_seconds: number | null;
};

export type ZoneLayout = {
  id: string;
  label: string;
  capacity: number;
  polygon: number[][];
  zone_type?: string;
  counts_for_occupancy?: boolean;
};

export type TableLayout = {
  floor_plan: { name: string; image_width: number; image_height: number };
  tables: ZoneLayout[];
  zones?: ZoneLayout[];
};

export type Health = {
  status: string;
  mode: string;
  pipeline: Record<string, unknown>;
  database: string;
  metrics: {
    fps?: number;
    processed_fps?: number;
    camera_fps?: number;
    inference_ms_avg?: number;
    inference_ms_p95?: number;
    e2e_ms_avg?: number;
    e2e_ms_p95?: number;
    frames_processed?: number;
  };
};

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`${path} failed: ${res.status}`);
  return res.json() as Promise<T>;
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: authHeaders(body ? { "Content-Type": "application/json" } : undefined),
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${path} failed: ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  health: () => get<Health>("/api/v1/health"),
  live: () => get<LiveOccupancy>("/api/v1/occupancy/live"),
  layout: () => get<TableLayout>("/api/v1/tables/layout"),
  events: () => get<EventItem[]>("/api/v1/events?limit=40"),
  alerts: () => get<AlertItem[]>("/api/v1/alerts?limit=30"),
  hourly: () => get<HourlyPoint[]>("/api/v1/analytics/hourly"),
  turnover: () => get<TurnoverStat[]>("/api/v1/analytics/turnover"),
  start: (source: "synthetic" | "webcam" = "synthetic") =>
    post<{ running: boolean; message?: string }>("/api/v1/pipeline/start", {
      source,
    }),
  stop: () => post<{ running: boolean }>("/api/v1/pipeline/stop"),
};
