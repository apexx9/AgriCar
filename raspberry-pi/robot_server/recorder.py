"""Records the (annotated) video to MP4 on the Pi, plus a CSV of detections."""

from __future__ import annotations

import csv
import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .frames import FrameHub

log = logging.getLogger("recorder")


class Recorder:
    def __init__(self, hub: FrameHub, directory: str, fps: float,
                 render: Callable[[object], object]) -> None:
        """render(frame) -> BGR image to write (lets us reuse the overlay)."""
        self.hub = hub
        self.directory = Path(directory)
        self.fps = fps
        self.render = render
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.path: Optional[Path] = None
        self._csv_lock = threading.Lock()
        self._csv = None
        self._csv_writer = None

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> Optional[str]:
        if self.active:
            return str(self.path)
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = self.directory / f"run-{stamp}.mp4"
        self._csv = open(self.directory / f"run-{stamp}-detections.csv", "w", newline="")
        self._csv_writer = csv.writer(self._csv)
        self._csv_writer.writerow(["unix_time", "frame_id", "label", "category", "score",
                                   "x1", "y1", "x2", "y2"])
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)
        self._thread.start()
        log.info("recording to %s", self.path)
        return str(self.path)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None
        with self._csv_lock:
            if self._csv:
                self._csv.close()
            self._csv = self._csv_writer = None

    def log_detections(self, result) -> None:
        with self._csv_lock:
            if not self._csv_writer:
                return
            for d in result.items:
                box = d.box or [None] * 4
                self._csv_writer.writerow([f"{result.timestamp:.3f}", result.frame_id, d.label,
                                           d.category, f"{d.score:.3f}", *box])

    def _run(self) -> None:
        import cv2

        writer = None
        period = 1.0 / self.fps
        last_id = 0
        next_t = time.monotonic()
        try:
            while not self._stop.is_set():
                frame = self.hub.wait_newer(last_id, timeout=1.0)
                if frame is None:
                    continue
                last_id = frame.id
                img = self.render(frame)
                if img is None:
                    continue
                if writer is None:
                    h, w = img.shape[:2]
                    writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"mp4v"),
                                             self.fps, (w, h))
                writer.write(img)
                next_t += period
                delay = next_t - time.monotonic()
                if delay > 0:
                    self._stop.wait(delay)
                else:
                    next_t = time.monotonic()
        finally:
            if writer is not None:
                writer.release()
            log.info("recording saved: %s", self.path)
