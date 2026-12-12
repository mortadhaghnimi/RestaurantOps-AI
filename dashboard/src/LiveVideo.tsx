import { useEffect, useState } from "react";

type Props = {
  running: boolean;
};

export function LiveVideo({ running }: Props) {
  const [bust, setBust] = useState(0);
  const streamUrl = `/api/v1/stream/annotated?t=${bust}`;

  useEffect(() => {
    // Remount stream when pipeline restarts so the browser reconnects.
    setBust((n) => n + 1);
  }, [running]);

  return (
    <div className="video-shell">
      <img
        className="video-feed"
        src={streamUrl}
        alt="Annotated live tracking feed"
      />
      {!running ? (
        <div className="video-placeholder" style={{ position: "absolute", inset: 0 }}>
          Click <strong>Start real camera</strong> — YOLO will detect people on
          your webcam with boxes + circles.
        </div>
      ) : null}
    </div>
  );
}
