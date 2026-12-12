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
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);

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

  const pipelineRunning = Boolean(
    (health?.pipeline as { running?: boolean } | undefined)?.running,
  );
  const metrics = health?.metrics ?? {};
  const fps = Number(metrics.processed_fps ?? metrics.fps ?? 0) || null;
  const freshness = occupancy?.data_freshness ?? "unavailable";

  const statusDot =
    !pipelineRunning ? "off" : freshness === "fresh" ? "on" : "warn";

  const selectedTable =
    occupancy?.tables.find((t) => t.table_id === selectedTableId) ?? null;

  const attentionTables =
    occupancy?.tables.filter((t) => t.status === "cleaning_candidate") ?? [];

  const tableCount =
    occupancy?.table_count ??
    occupancy?.tables.filter((t) => t.counts_for_occupancy !== false).length ??
    0;

  const statusLabel = useMemo(() => {
    if (!pipelineRunning) return "Idle";
    if (freshness === "fresh") return "Live";
    if (freshness === "stale") return "Warming up";
    return "Connected";
  }, [pipelineRunning, freshness]);

  const onStart = async () => {
    setBusy(true);
    try {
      await api.start("webcam");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Start failed");
    } finally {
      setBusy(false);
    }
  };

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

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand-block">
          <h1>RestaurantOps</h1>
          <p className="tagline">Live floor occupancy from your camera</p>
        </div>
        <div className="top-actions">
          <span className="status-pill">
            <span className={`dot ${statusDot}`} />
            {statusLabel}
            {fps != null && pipelineRunning ? ` · ${fps.toFixed(1)} fps` : ""}
          </span>
          <button className="btn btn-primary" disabled={busy} onClick={onStart}>
            Start camera
          </button>
          <button className="btn" disabled={busy} onClick={onStop}>
            Stop
          </button>
        </div>
      </header>

      {error ? (
        <div className="error">
          {error}. Close other apps using the webcam, then press{" "}
          <strong>Start camera</strong>.
        </div>
      ) : null}

      <div className="workspace">
        <section className="camera-stage">
          <div className="panel">
            <div className="camera-head">
              <h2>Floor camera</h2>
              <span className="camera-meta">anonymous tracks · no faces</span>
            </div>
            <LiveVideo
              running={pipelineRunning}
              people={occupancy?.person_count ?? 0}
              occupied={occupancy?.occupied_tables ?? 0}
              tableCount={tableCount}
              fps={fps}
              mode={occupancy?.mode ?? "live"}
            />
            <div className="legend-row">
              <span>
                <i className="swatch round" style={{ background: "#5b8cff" }} />{" "}
                Person
              </span>
              <span>
                <i className="swatch" style={{ background: "#5ecf97" }} /> Occupied
              </span>
              <span>
                <i className="swatch" style={{ background: "#7d8f86" }} /> Vacant
              </span>
              <span>
                <i className="swatch" style={{ background: "#e0a35a" }} /> Needs
                attention
              </span>
            </div>
          </div>
        </section>

        <aside className="ops-rail">
          <div className="kpi-strip">
            <div className="kpi">
              <div className="label">Occupancy</div>
              <div className="value">
                {(occupancy?.occupancy_pct ?? 0).toFixed(0)}%
              </div>
              <div className="hint">
                {occupancy?.occupied_tables ?? 0}/{tableCount} tables
              </div>
            </div>
            <div className="kpi">
              <div className="label">People</div>
              <div className="value">{occupancy?.person_count ?? 0}</div>
              <div className="hint">On the floor now</div>
            </div>
            <div className="kpi">
              <div className="label">Attention</div>
              <div className="value">{occupancy?.cleaning_candidates ?? 0}</div>
              <div className="hint">Tables to check</div>
            </div>
            <div className="kpi">
              <div className="label">Throughput</div>
              <div className="value">
                {fps != null ? fps.toFixed(1) : "—"}
              </div>
              <div className="hint">
                {metrics.inference_ms_p95 != null
                  ? `p95 ${Number(metrics.inference_ms_p95).toFixed(0)} ms`
                  : "processed fps"}
              </div>
            </div>
          </div>

          <section className="panel">
            <h2>Floor map</h2>
            <p className="sub">Click a table for live detail</p>
            <FloorPlan
              layout={layout}
              occupancy={occupancy}
              selectedId={selectedTableId}
              onSelect={(id) =>
                setSelectedTableId((cur) => (cur === id ? null : id))
              }
            />
            {selectedTable ? (
              <div className="selected-table-card">
                <strong>{selectedTable.label}</strong>
                <span>
                  {selectedTable.status.replace("_", " ")} ·{" "}
                  {selectedTable.occupant_count} people
                </span>
                <span className="meta">
                  tracks{" "}
                  {selectedTable.track_ids.length
                    ? selectedTable.track_ids.join(", ")
                    : "—"}
                  {selectedTable.occupied_since
                    ? ` · since ${fmtTime(selectedTable.occupied_since)}`
                    : ""}
                </span>
              </div>
            ) : (
              <div className="muted" style={{ marginTop: 10 }}>
                Select a table on the map
              </div>
            )}
          </section>

          <section className="panel">
            <h2>Needs attention</h2>
            <div className="list">
              {attentionTables.length === 0 ? (
                <div className="muted">All clear</div>
              ) : (
                attentionTables.map((t) => (
                  <div
                    className="list-item"
                    key={t.table_id}
                    style={{ cursor: "pointer" }}
                    onClick={() => setSelectedTableId(t.table_id)}
                  >
                    <div className="when">{fmtTime(t.vacant_since)}</div>
                    <div>
                      <div className="title">{t.label}</div>
                      <div className="meta">{t.notes || "Check this table"}</div>
                    </div>
                    <span className="badge inferred">attention</span>
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="panel">
            <h2>Live activity</h2>
            <div className="list">
              {events.length === 0 ? (
                <div className="muted">Waiting for movement…</div>
              ) : (
                events.slice(0, 10).map((e, idx) => (
                  <div
                    className="list-item"
                    key={`${e.id ?? idx}-${e.timestamp}`}
                    style={{ cursor: e.table_id ? "pointer" : undefined }}
                    onClick={() => {
                      if (e.table_id) setSelectedTableId(e.table_id);
                    }}
                  >
                    <div className="when">{fmtTime(e.timestamp)}</div>
                    <div>
                      <div className="title">
                        {e.event_type.replaceAll("_", " ")}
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
            <div className="chart-wrap">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={hourly}>
                  <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                  <XAxis
                    dataKey="hour"
                    tick={{ fill: "#7f9086", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    unit="%"
                    width={32}
                    tick={{ fill: "#7f9086", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#1b2621",
                      border: "1px solid rgba(255,255,255,0.12)",
                      borderRadius: 10,
                    }}
                    formatter={(v) => [
                      `${Number(v).toFixed(1)}%`,
                      "Avg occupancy",
                    ]}
                  />
                  <Bar
                    dataKey="avg_occupancy_pct"
                    fill="#d4a35c"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="panel">
            <h2>Alerts</h2>
            <div className="list">
              {alerts.length === 0 ? (
                <div className="muted">No alerts</div>
              ) : (
                alerts.slice(0, 6).map((a: AlertItem) => (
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
              {turnover.length === 0 ? (
                <div className="muted">No turnover yet</div>
              ) : (
                turnover.map((t: TurnoverStat) => (
                  <div
                    className="list-item"
                    key={t.table_id}
                    style={{ cursor: "pointer" }}
                    onClick={() => setSelectedTableId(t.table_id)}
                  >
                    <div className="when">{t.turnovers}×</div>
                    <div>
                      <div className="title">{t.label}</div>
                      <div className="meta">
                        avg {fmtSeconds(t.avg_dwell_seconds)}
                      </div>
                    </div>
                    <span className="badge observed">observed</span>
                  </div>
                ))
              )}
            </div>
          </section>
        </aside>
      </div>

      <p className="footer-note">
        Privacy-first: temporary anonymous IDs only. Table zones are calibrated
        in <code>configs/tables_webcam.yaml</code> to match your camera view.
      </p>
    </div>
  );
}
