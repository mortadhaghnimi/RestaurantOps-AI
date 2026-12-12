import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  api,
  type AlertItem,
  type EventItem,
  type Health,
  type HourlyPoint,
  type LiveOccupancy,
  type TableLayout,
  type TurnoverStat,
} from "./api";
import { FloorPlan } from "./FloorPlan";
import { LiveVideo } from "./LiveVideo";

function fmtTime(ts: number | null | undefined): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function fmtSeconds(v: number | null | undefined): string {
  if (v == null) return "—";
  const m = Math.floor(v / 60);
  const s = Math.round(v % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

export default function App() {
  const [occupancy, setOccupancy] = useState<LiveOccupancy | null>(null);
  const [layout, setLayout] = useState<TableLayout | null>(null);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [hourly, setHourly] = useState<HourlyPoint[]>([]);
  const [turnover, setTurnover] = useState<TurnoverStat[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    try {
      const [h, live, ev, al, hr, to] = await Promise.all([
        api.health(),
        api.live(),
        api.events(),
        api.alerts(),
        api.hourly(),
        api.turnover(),
      ]);
      setHealth(h);
      setOccupancy(live);
      setEvents(ev);
      setAlerts(al);
      setHourly(hr);
      setTurnover(to);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to reach API");
    }
  };

  useEffect(() => {
    api.layout().then(setLayout).catch((e) => setError(String(e)));
    refresh();
    const id = window.setInterval(refresh, 2000);
    return () => window.clearInterval(id);
  }, []);

  const modeLabel = useMemo(() => {
    const freshness = occupancy?.data_freshness ?? "unavailable";
    const mode = occupancy?.mode ?? health?.mode ?? "unknown";
    return { freshness, mode };
  }, [occupancy, health]);

  const attentionTables =
    occupancy?.tables.filter((t) => t.status === "cleaning_candidate") ?? [];

  const onStart = async (source: "synthetic" | "webcam" = "webcam") => {
    setBusy(true);
    try {
      await api.start(source);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Start failed");
    } finally {
      setBusy(false);
    }
  };

  const pipelineRunning = Boolean(
    (health?.pipeline as { running?: boolean } | undefined)?.running,
  );

  const onStop = async () => {
    setBusy(true);
    try {
      await api.stop();
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Stop failed");
    } finally {
      setBusy(false);
    }
  };

  const metrics = health?.metrics ?? {};
  const sourceKind = String(
    (health?.pipeline as { source_kind?: string } | undefined)?.source_kind ?? "",
  );

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand-block">
          <h1>RestaurantOps</h1>
          <p>
            Left: real camera with person tracking. Right: live operations
            metrics — anonymous IDs only, no facial recognition.
          </p>
        </div>
        <div className="top-actions">
          <span className="mode-chip">
            <span className={`mode-dot ${modeLabel.freshness}`} />
            {sourceKind || modeLabel.mode} · {modeLabel.freshness}
          </span>
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={() => onStart("webcam")}
          >
            Start real camera
          </button>
          <button className="btn" disabled={busy} onClick={onStop}>
            Stop
          </button>
        </div>
      </header>

      {error ? (
        <div className="error">
          {error}. Close other apps using the webcam, then click{" "}
          <strong>Start real camera</strong>.
        </div>
      ) : null}

      <div className="workspace">
        {/* LEFT — real camera */}
        <section className="panel camera-panel">
          <h2>Real camera · live tracking</h2>
          <p className="sub">
            YOLO person detection + anonymous track IDs (boxes & circles). Table
            zones show occupied / vacant status. First start may download the
            model (~6 MB).
          </p>
          <LiveVideo running={pipelineRunning} />
          <div className="legend" style={{ marginTop: 10 }}>
            <span>
              <i className="swatch" style={{ background: "#2864ff" }} /> Person
              track
            </span>
            <span>
              <i className="swatch" style={{ background: "#b7dfd0" }} /> Table
              occupied
            </span>
            <span>
              <i className="swatch" style={{ background: "#d9e2ea" }} /> Table
              vacant
            </span>
          </div>
        </section>

        {/* RIGHT — ops dashboard */}
        <aside className="ops-column">
          <section className="kpi-row kpi-row-compact">
            <div className="kpi">
              <div className="label">Occupancy</div>
              <div className="value">
                {(occupancy?.occupancy_pct ?? 0).toFixed(0)}%
              </div>
              <div className="hint">
                {occupancy?.occupied_tables ?? 0}/
                {occupancy?.table_count ??
                  occupancy?.tables.filter((t) => t.counts_for_occupancy !== false)
                    .length ??
                  0}{" "}
                tables · entrance excluded
              </div>
            </div>
            <div className="kpi">
              <div className="label">People</div>
              <div className="value">{occupancy?.person_count ?? 0}</div>
              <div className="hint">Anon track IDs</div>
            </div>
            <div className="kpi">
              <div className="label">Attention</div>
              <div className="value">{occupancy?.cleaning_candidates ?? 0}</div>
              <div className="hint">Inferred only</div>
            </div>
            <div className="kpi">
              <div className="label">Processed FPS</div>
              <div className="value">
                {(metrics.processed_fps ?? metrics.fps) != null
                  ? Number(metrics.processed_fps ?? metrics.fps).toFixed(1)
                  : "—"}
              </div>
              <div className="hint">
                inf p95{" "}
                {metrics.inference_ms_p95 != null
                  ? `${Number(metrics.inference_ms_p95).toFixed(0)}ms`
                  : "—"}
                {metrics.camera_fps != null
                  ? ` · cam ${Number(metrics.camera_fps).toFixed(0)}`
                  : ""}
              </div>
            </div>
          </section>

          <section className="panel">
            <h2>{layout?.floor_plan.name ?? "Floor status"}</h2>
            <p className="sub">Table states from the live camera ROIs.</p>
            <FloorPlan layout={layout} occupancy={occupancy} />
          </section>

          <section className="panel">
            <h2>Needs attention</h2>
            <div className="list">
              {attentionTables.length === 0 ? (
                <div className="muted">No cleaning candidates.</div>
              ) : (
                attentionTables.map((t) => (
                  <div className="list-item" key={t.table_id}>
                    <div className="when">{fmtTime(t.vacant_since)}</div>
                    <div>
                      <div className="title">{t.label}</div>
                      <div className="meta">{t.notes || "Inferred"}</div>
                    </div>
                    <span className="badge inferred">inferred</span>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel">
            <h2>Live events</h2>
            <div className="list">
              {events.length === 0 ? (
                <div className="muted">Waiting for detections…</div>
              ) : (
                events.slice(0, 12).map((e, idx) => (
                  <div className="list-item" key={`${e.id ?? idx}-${e.timestamp}`}>
                    <div className="when">{fmtTime(e.timestamp)}</div>
                    <div>
                      <div className="title">
                        {e.event_type}
                        {e.table_id ? ` · ${e.table_id}` : ""}
                      </div>
                    </div>
                    <span className={`badge ${e.evidence}`}>{e.evidence}</span>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel">
            <h2>Occupancy by hour</h2>
            <div className="chart-wrap chart-wrap-sm">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={hourly}>
                  <CartesianGrid stroke="#d5dee8" vertical={false} />
                  <XAxis dataKey="hour" tickFormatter={(h) => `${h}`} />
                  <YAxis unit="%" width={36} />
                  <Tooltip
                    formatter={(v) => [
                      `${Number(v).toFixed(1)}%`,
                      "Avg occupancy",
                    ]}
                  />
                  <Bar
                    dataKey="avg_occupancy_pct"
                    fill="#0f4c5c"
                    radius={[3, 3, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="panel">
            <h2>Alerts</h2>
            <div className="list">
              {alerts.length === 0 ? (
                <div className="muted">No alerts.</div>
              ) : (
                alerts.slice(0, 8).map((a: AlertItem) => (
                  <div className="list-item" key={a.id}>
                    <div className="when">{fmtTime(a.timestamp)}</div>
                    <div>
                      <div className="title">{a.message}</div>
                    </div>
                    <span className={`badge ${a.evidence}`}>{a.evidence}</span>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel">
            <h2>Turnover</h2>
            <div className="list">
              {turnover.map((t: TurnoverStat) => (
                <div className="list-item" key={t.table_id}>
                  <div className="when">{t.turnovers}×</div>
                  <div>
                    <div className="title">{t.label}</div>
                    <div className="meta">avg {fmtSeconds(t.avg_dwell_seconds)}</div>
                  </div>
                  <span className="badge observed">observed</span>
                </div>
              ))}
            </div>
          </section>
        </aside>
      </div>

      <p className="footer-note">
        Privacy: anonymous temporary track IDs · no face recognition · calibrate
        table zones in <code>configs/tables_webcam.yaml</code> to match your
        camera view.
      </p>
    </div>
  );
}
