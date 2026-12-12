"""Latest-frame hub shared by the camera, the detector and the video clients.

Low latency rule: nobody queues frames. Each consumer always takes the newest
frame and silently skips any it was too slow to see.
"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Frame:
    id: int
    jpeg: bytes
    t_capture: float  # time.monotonic() when the Pi received it
    _decoded: Optional[object] = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def image(self):
        """Decode once (BGR numpy array) and cache; safe across threads."""
        with self._lock:
            if self._decoded is None:
                import cv2
                import numpy as np

                arr = np.frombuffer(self.jpeg, dtype=np.uint8)
                self._decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            return self._decoded


class FrameHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._frame: Optional[Frame] = None
        self._next_id = 1
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._async_waiters: set[asyncio.Future] = set()
        self._fps_count = 0
        self._fps_t0 = time.monotonic()
        self.fps = 0.0
        self.connected = False

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    # -- producer (camera thread) ------------------------------------------
    def publish(self, jpeg: bytes) -> Frame:
        now = time.monotonic()
        with self._cond:
            frame = Frame(id=self._next_id, jpeg=jpeg, t_capture=now)
            self._next_id += 1
            self._frame = frame
            self._cond.notify_all()
            self._fps_count += 1
            if now - self._fps_t0 >= 1.0:
                self.fps = self._fps_count / (now - self._fps_t0)
                self._fps_count = 0
                self._fps_t0 = now
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._wake_async)
        return frame

    def _wake_async(self) -> None:
        waiters, self._async_waiters = self._async_waiters, set()
        for fut in waiters:
            if not fut.done():
                fut.set_result(None)

    # -- consumers ----------------------------------------------------------
    def latest(self) -> Optional[Frame]:
        with self._lock:
            return self._frame

    def wait_newer(self, after_id: int, timeout: float = 1.0) -> Optional[Frame]:
        """Blocking wait (threads) for a frame newer than after_id."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._frame is None or self._frame.id <= after_id:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
            return self._frame

    async def wait_newer_async(self, after_id: int, timeout: float = 2.0) -> Optional[Frame]:
        """Async wait (event loop) for a frame newer than after_id."""
        frame = self.latest()
        if frame is not None and frame.id > after_id:
            return frame
        fut = asyncio.get_running_loop().create_future()
        self._async_waiters.add(fut)
        try:
            await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return None
        finally:
            self._async_waiters.discard(fut)
        frame = self.latest()
        return frame if frame is not None and frame.id > after_id else None
