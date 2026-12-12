"""Pulls the ESP32-CAM MJPEG stream into the FrameHub.

A hand-rolled MJPEG parser is used instead of ffmpeg or cv2.VideoCapture:
both of those buffer several frames internally, which adds hundreds of
milliseconds of delay. Here every JPEG is published the moment its last
byte arrives.
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.request

from .frames import FrameHub

log = logging.getLogger("camera")

SOI = b"\xff\xd8"  # JPEG start-of-image
EOI = b"\xff\xd9"  # JPEG end-of-image


class MjpegParser:
    """Incremental splitter: feed raw bytes, get complete JPEGs back.

    Works on the JPEG markers rather than the multipart headers, so it copes
    with any boundary string and with streams that omit Content-Length.
    """

    MAX_BUFFER = 4 * 1024 * 1024

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        self._buf.extend(chunk)
        frames: list[bytes] = []
        while True:
            start = self._buf.find(SOI)
            if start < 0:
                # keep a trailing 0xFF in case the marker is split
                del self._buf[:-1]
                break
            end = self._buf.find(EOI, start + 2)
            if end < 0:
                if start > 0:
                    del self._buf[:start]
                if len(self._buf) > self.MAX_BUFFER:
                    self._buf.clear()
                break
            frames.append(bytes(self._buf[start : end + 2]))
            del self._buf[: end + 2]
        return frames


class CameraReader(threading.Thread):
    def __init__(self, url: str, hub: FrameHub, reconnect_delay_s: float = 1.0,
                 read_timeout_s: float = 5.0) -> None:
        super().__init__(name="camera", daemon=True)
        self.url = url
        self.hub = hub
        self.reconnect_delay_s = reconnect_delay_s
        self.read_timeout_s = read_timeout_s
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self._read_stream()
            except Exception as exc:  # network errors, ESP32 reboots, ...
                log.warning("camera stream error: %s", exc)
            self.hub.connected = False
            if not self._stop.is_set():
                time.sleep(self.reconnect_delay_s)

    def _read_stream(self) -> None:
        log.info("connecting to camera %s", self.url)
        req = urllib.request.Request(self.url, headers={"User-Agent": "robot-server"})
        with urllib.request.urlopen(req, timeout=self.read_timeout_s) as resp:
            self.hub.connected = True
            log.info("camera connected")
            parser = MjpegParser()
            while not self._stop.is_set():
                # read1 returns as soon as *any* data is available
                chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(4096)
                if not chunk:
                    raise ConnectionError("camera closed the stream")
                for jpeg in parser.feed(chunk):
                    self.hub.publish(jpeg)


class TestPatternCamera(threading.Thread):
    """Synthetic camera for bench testing without the ESP32 (camera.url: test)."""

    def __init__(self, hub: FrameHub, fps: float = 20.0) -> None:
        super().__init__(name="camera-test", daemon=True)
        self.hub = hub
        self.period = 1.0 / fps
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        import cv2
        import numpy as np

        self.hub.connected = True
        n = 0
        while not self._stop.is_set():
            img = np.zeros((480, 640, 3), np.uint8)
            img[:] = (40, 90, 40)
            x = int(320 + 200 * np.sin(n / 20))
            cv2.circle(img, (x, 240), 40, (60, 200, 60), -1)
            cv2.putText(img, f"TEST PATTERN {n}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX,
                        1, (255, 255, 255), 2)
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                self.hub.publish(buf.tobytes())
            n += 1
            time.sleep(self.period)
