"""Video source abstractions: file, webcam, RTSP (stub), synthetic."""

from __future__ import annotations

import logging
import sys
import time
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class FramePacket:
    frame_id: int
    timestamp: float
    image_bgr: np.ndarray
    source: str
    width: int
    height: int
    # Optional synthetic GT boxes for scalability tests without a detector
    gt_xyxy: np.ndarray | None = None
    gt_confidence: np.ndarray | None = None


class VideoSource(ABC):
    @abstractmethod
    def frames(self) -> Iterator[FramePacket]:
        raise NotImplementedError

    @abstractmethod
    def release(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def health(self) -> dict:
        raise NotImplementedError


class OpenCVVideoSource(VideoSource):
    """File / webcam / RTSP via OpenCV with reconnect for stream sources."""

    def __init__(
        self,
        source: str | int,
        source_name: str = "opencv",
        reconnect_retries: int = 5,
        reconnect_delay_seconds: float = 2.0,
        is_stream: bool = False,
    ) -> None:
        self.source = source
        self.source_name = source_name
        self.reconnect_retries = reconnect_retries
        self.reconnect_delay_seconds = reconnect_delay_seconds
        self.is_stream = is_stream
        self._cap: cv2.VideoCapture | None = None
        self._opened = False
        self._frames_read = 0
        self._last_error: str | None = None
        self._open()

    def _open(self) -> None:
        # Windows MSMF often fails with -1072875772 when another app holds the cam
        # or after a hard reconnect. Prefer DirectShow for numeric webcam indexes.
        self._cap = self._open_capture(self.source)
        if self._cap is None or not self._cap.isOpened():
            self._last_error = f"Failed to open video source: {self.source}"
            raise RuntimeError(self._last_error)
        # Lower buffering so a stuck grab does not freeze the dashboard feed.
        try:
            self._cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:  # noqa: BLE001
            pass
        self._opened = True
        self._last_error = None

    @staticmethod
    def _open_capture(source: str | int) -> cv2.VideoCapture | None:
        is_index = isinstance(source, int) or (isinstance(source, str) and str(source).isdigit())
        if is_index and sys.platform == "win32":
            idx = int(source)
            for backend, name in (
                (cv2.CAP_DSHOW, "DSHOW"),
                (cv2.CAP_MSMF, "MSMF"),
            ):
                cap = cv2.VideoCapture(idx, backend)
                if cap.isOpened():
                    logger.info("Opened webcam index=%s via %s", idx, name)
                    return cap
                cap.release()
            return cv2.VideoCapture(idx)
        return cv2.VideoCapture(source)

    def frames(self) -> Iterator[FramePacket]:
        assert self._cap is not None
        frame_id = 0
        while True:
            ok, image = self._cap.read()
            if not ok:
                if self.is_stream:
                    if not self._reconnect():
                        break
                    continue
                break
            h, w = image.shape[:2]
            packet = FramePacket(
                frame_id=frame_id,
                timestamp=time.time(),
                image_bgr=image,
                source=self.source_name,
                width=w,
                height=h,
            )
            self._frames_read += 1
            frame_id += 1
            yield packet

    def _reconnect(self) -> bool:
        for attempt in range(1, self.reconnect_retries + 1):
            logger.warning(
                "Stream read failed; reconnect attempt %d/%d",
                attempt,
                self.reconnect_retries,
            )
            self.release()
            time.sleep(self.reconnect_delay_seconds)
            try:
                self._open()
                return True
            except RuntimeError as exc:
                self._last_error = str(exc)
        return False

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self._opened = False

    def health(self) -> dict:
        return {
            "source": self.source_name,
            "opened": self._opened,
            "frames_read": self._frames_read,
            "last_error": self._last_error,
            "is_stream": self.is_stream,
        }


def create_video_source(
    kind: str,
    path: str | None = None,
    webcam_index: int = 0,
    rtsp_url: str | None = None,
    reconnect_retries: int = 5,
    reconnect_delay_seconds: float = 2.0,
) -> VideoSource:
    kind = kind.lower()
    if kind == "file":
        if not path:
            raise ValueError("file source requires path")
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(path)
        return OpenCVVideoSource(
            str(p),
            source_name=f"file:{p.name}",
            reconnect_retries=0,
            is_stream=False,
        )
    if kind == "webcam":
        return OpenCVVideoSource(
            webcam_index,
            source_name=f"webcam:{webcam_index}",
            reconnect_retries=reconnect_retries,
            reconnect_delay_seconds=reconnect_delay_seconds,
            is_stream=True,
        )
    if kind == "rtsp":
        if not rtsp_url:
            raise ValueError("rtsp source requires rtsp_url")
        return OpenCVVideoSource(
            rtsp_url,
            source_name="rtsp",
            reconnect_retries=reconnect_retries,
            reconnect_delay_seconds=reconnect_delay_seconds,
            is_stream=True,
        )
    if kind == "synthetic":
        from restaurantops.synthetic.demo_generator import SyntheticVideoSource

        return SyntheticVideoSource()
    raise ValueError(f"Unknown video source kind: {kind}")
