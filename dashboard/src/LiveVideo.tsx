import { useEffect, useRef, useState } from "react";

type Props = {
  running: boolean;
  people?: number;
  occupied?: number;
  tableCount?: number;
  fps?: number | null;
  mode?: string;
};

function buildSnapshotUrl(bust: number): string {
  const apiKey = import.meta.env.VITE_API_KEY ?? "";
  const params = new URLSearchParams({ t: String(bust) });
  if (apiKey) params.set("api_key", apiKey);
  // Snapshot polling is more reliable than MJPEG through the Vite proxy on Windows.
  return `/api/v1/stream/snapshot.jpg?${params.toString()}`;
}

export function LiveVideo({
  running,
  people = 0,
  occupied = 0,
  tableCount = 0,
  fps = null,
  mode = "live",
}: Props) {
  const [src, setSrc] = useState<string | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  const bustRef = useRef(0);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (timerRef.current != null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setFailed(false);

    if (!running) {
      setSrc(undefined);
      return;
    }

    const tick = () => {
      bustRef.current += 1;
      setSrc(buildSnapshotUrl(bustRef.current));
    };
    tick();
    // ~8–10 UI fps is enough for ops console and keeps the proxy stable.
    timerRef.current = window.setInterval(tick, 120);

    return () => {
      if (timerRef.current != null) {
        window.clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [running]);

  return (
    <div className="video-shell">
      {running && src ? (
        <img
          className="video-feed"
          src={src}
          alt="Live floor camera"
          onLoad={() => setFailed(false)}
          onError={() => setFailed(true)}
        />
      ) : null}

      {!running ? (
        <div className="video-placeholder">
          <div>
            <div style={{ fontSize: "1.15rem", marginBottom: 8, color: "#eef3ef" }}>
              Camera is idle
            </div>
            Press <strong>Start camera</strong> to begin live tracking.
          </div>
        </div>
      ) : null}

      {running && failed ? (
        <div className="video-placeholder">
          <div>
            <div style={{ fontSize: "1.15rem", marginBottom: 8, color: "#eef3ef" }}>
              Waiting for camera frames…
            </div>
            If this stays blank, close Zoom/Teams/Camera app and press Start again.
          </div>
        </div>
      ) : null}

      {running && !failed ? (
        <div className="video-hud">
          <span className="hud-chip">{mode}</span>
          <span className="hud-chip">{people} people</span>
          <span className="hud-chip">
            {occupied}/{tableCount} tables
          </span>
          <span className="hud-chip">
            {fps != null ? `${fps.toFixed(1)} fps` : "— fps"}
          </span>
        </div>
      ) : null}
    </div>
  );
}
