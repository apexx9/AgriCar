"""aiohttp application: WebSocket control channel + MJPEG video for the app.

    ws://<pi>:5000/ws            controls, telemetry, detections (JSON)
    http://<pi>:5000/stream.mjpg live video with detection overlay
    http://<pi>:5000/snapshot.jpg
    http://<pi>:5000/health
    http://<pi>:5000/            browser test page
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Optional

from aiohttp import WSMsgType, web

from . import overlay, telemetry
from .camera import CameraReader, TestPatternCamera
from .detector import DetectionResult, DetectorWorker
from .frames import Frame, FrameHub
from .motors import DriveController
from .protocol import parse_message
from .recorder import Recorder

log = logging.getLogger("server")

BOUNDARY = "frame"
DETECTION_STALE_S = 1.0  # don't draw boxes older than this


class RobotServer:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.hub = FrameHub()
        cam = cfg["camera"]
        if str(cam["url"]).lower() == "test":
            self.camera = TestPatternCamera(self.hub)
        else:
            self.camera = CameraReader(cam["url"], self.hub, cam["reconnect_delay_s"],
                                       cam["read_timeout_s"])
        self.drive = DriveController(cfg["motors"])
        self.detector = DetectorWorker(self.hub, cfg["detector"], self._detection_from_thread)
        self.recorder = Recorder(self.hub, cfg["recording"]["directory"],
                                 float(cfg["recording"]["fps"]), self._render_image)
        self.cpu = telemetry.CpuLoad()

        self.mode = "MANUAL"
        self.clients: set[web.WebSocketResponse] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._tasks: list[asyncio.Task] = []
        self._pause_until = 0.0
        self._last_app_msg = 0.0
        self._jpeg_cache: tuple[int, int, bytes] | None = None  # (frame_id, result_id, jpeg)
        self._jpeg_lock = threading.Lock()

    # ------------------------------------------------------------------ app
    def build_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/ws", self.handle_ws)
        app.router.add_get("/stream.mjpg", self.handle_stream)
        app.router.add_get("/stream", self.handle_stream)
        app.router.add_get("/snapshot.jpg", self.handle_snapshot)
        app.router.add_get("/health", self.handle_health)
        app.router.add_get("/", self.handle_index)
        app.on_startup.append(self._on_startup)
        app.on_cleanup.append(self._on_cleanup)
        return app

    async def _on_startup(self, app: web.Application) -> None:
        self._loop = asyncio.get_running_loop()
        self.hub.bind_loop(self._loop)
        self.camera.start()
        self.drive.start()
        self.detector.start()
        self._tasks = [asyncio.create_task(self._telemetry_loop()),
                       asyncio.create_task(self._autonomy_loop())]
        log.info("robot server up on port %s", self.cfg["server"]["port"])

    async def _on_cleanup(self, app: web.Application) -> None:
        for t in self._tasks:
            t.cancel()
        self.recorder.stop()
        self.detector.stop()
        self.camera.stop()
        self.drive.close()
        for ws in list(self.clients):
            await ws.close()

    # ------------------------------------------------------------ messaging
    async def _send(self, ws: web.WebSocketResponse, payload: dict) -> None:
        try:
            await ws.send_str(json.dumps(payload, separators=(",", ":")))
        except (ConnectionResetError, RuntimeError):
            pass

    async def broadcast(self, payload: dict) -> None:
        if self.clients:
            await asyncio.gather(*(self._send(ws, payload) for ws in list(self.clients)))

    def _detection_from_thread(self, result: DetectionResult) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._on_detection, result)

    def _on_detection(self, result: DetectionResult) -> None:
        if self.recorder.active:
            self.recorder.log_detections(result)
        pause_cats = set(self.cfg["autonomous"]["pause_categories"])
        if self.mode == "AUTONOMOUS" and any(d.category in pause_cats for d in result.items):
            self._pause_until = time.monotonic() + float(self.cfg["autonomous"]["pause_on_detection_s"])
        asyncio.ensure_future(self.broadcast({"type": "detections", "data": result.to_dict()}))

    def robot_info(self, request: web.Request) -> dict:
        return {
            "name": self.cfg["server"]["robot_name"],
            "features": {"camera": True, "recording": True, "autonomous": True,
                         "telemetry": True, "detection": self.detector.active},
            "video": {"path": "/stream.mjpg", "port": self.cfg["server"]["port"]},
            "mode": self.mode,
        }

    def telemetry_payload(self) -> dict:
        latest = self.detector.latest
        return {
            "battery": telemetry.battery_percent(),
            "cpuTemp": telemetry.cpu_temp_c(),
            "cpuLoad": self.cpu.percent(),
            "uptime": telemetry.uptime_s(),
            "mode": self.mode,
            "recording": self.recorder.active,
            "camera": {"connected": self.hub.connected, "fps": round(self.hub.fps, 1)},
            "detector": {"active": self.detector.active, "enabled": self.detector.enabled,
                         "fps": round(self.detector.fps, 1),
                         "inferenceMs": round(latest.inference_ms, 1) if latest else None},
            "motors": self.drive.state,
            "clients": len(self.clients),
        }

    async def _telemetry_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            await self.broadcast({"type": "telemetry", "data": self.telemetry_payload()})

    async def _autonomy_loop(self) -> None:
        crawl = float(self.cfg["autonomous"]["crawl_speed"])
        while True:
            await asyncio.sleep(0.1)
            if self.mode != "AUTONOMOUS":
                continue
            if not self.clients or time.monotonic() - self._last_app_msg > 3.0:
                # nobody is watching (or the app went quiet): never drive unattended
                self.mode = "MANUAL"
                self.drive.stop()
                continue
            if time.monotonic() < self._pause_until:
                self.drive.tank(0.0, 0.0)
            else:
                self.drive.drive(crawl, 0.0)

    async def set_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        self._pause_until = 0.0
        self.drive.stop()
        log.info("mode -> %s", mode)
        await self.broadcast({"type": "status", "data": f"mode:{mode}"})

    # ------------------------------------------------------------ websocket
    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=5.0, max_msg_size=64 * 1024)
        await ws.prepare(request)
        self.clients.add(ws)
        peer = request.remote
        log.info("app connected: %s (%d clients)", peer, len(self.clients))
        await self._send(ws, {"type": "welcome", "message": f"Connected to {self.cfg['server']['robot_name']}",
                              "robot": self.robot_info(request)})
        await self._send(ws, {"type": "status", "data": "connected"})
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    await self._handle_text(ws, msg.data)
                elif msg.type == WSMsgType.ERROR:
                    log.warning("ws error: %s", ws.exception())
        finally:
            self.clients.discard(ws)
            if not self.clients:
                self.drive.stop()
            log.info("app disconnected: %s (%d clients)", peer, len(self.clients))
        return ws

    async def _handle_text(self, ws: web.WebSocketResponse, text: str) -> None:
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            await self._send(ws, {"type": "error", "message": "invalid JSON"})
            return
        self._last_app_msg = time.monotonic()
        cmd = parse_message(raw)

        if cmd.kind == "drive":
            if self.mode == "AUTONOMOUS" and (cmd.speed or cmd.turn):
                await self.set_mode("MANUAL")  # touching the stick takes over
            if self.mode == "MANUAL":
                if cmd.hold and (cmd.speed or cmd.turn):
                    self.drive.drive(cmd.speed, cmd.turn)
                else:
                    self.drive.stop()
        elif cmd.kind == "tank":
            if self.mode == "AUTONOMOUS" and (cmd.left or cmd.right):
                await self.set_mode("MANUAL")
            self.drive.tank(cmd.left, cmd.right)
        elif cmd.kind == "stop":
            if self.mode != "MANUAL":
                await self.set_mode("MANUAL")
            self.drive.stop(emergency=True)
            await self.broadcast({"type": "status", "data": "stopped"})
        elif cmd.kind == "mode" and cmd.value:
            await self.set_mode(cmd.value)
        elif cmd.kind == "record" and cmd.value:
            if cmd.value == "start":
                path = self.recorder.start()
                await self.broadcast({"type": "status", "data": f"recording:{path}"})
            else:
                self.recorder.stop()
                await self.broadcast({"type": "status", "data": "recording:stopped"})
        elif cmd.kind == "detector":
            self.detector.enabled = bool(cmd.value)
        elif cmd.kind == "ping":
            await self._send(ws, {"type": "pong", "t": cmd.value})
        else:
            await self._send(ws, {"type": "error", "message": "unknown message"})

    # ---------------------------------------------------------------- video
    def _fresh_result(self) -> Optional[DetectionResult]:
        r = self.detector.latest
        if r is None or not r.items or time.time() - r.timestamp > DETECTION_STALE_S:
            return None
        return r

    def _render_image(self, frame: Frame):
        img = frame.image()
        if img is None:
            return None
        return overlay.draw(img, self._fresh_result()) if self.cfg["stream"]["overlay"] else img

    def _jpeg_for(self, frame: Frame) -> bytes:
        """Annotated JPEG for a frame, shared by all clients (one encode per frame)."""
        result = self._fresh_result() if self.cfg["stream"]["overlay"] else None
        if result is None:
            return frame.jpeg  # nothing to draw: zero-copy pass-through
        key = (frame.id, result.frame_id)
        with self._jpeg_lock:
            if self._jpeg_cache and self._jpeg_cache[:2] == key:
                return self._jpeg_cache[2]
        import cv2

        img = frame.image()
        if img is None:
            return frame.jpeg
        ok, buf = cv2.imencode(".jpg", overlay.draw(img, result),
                               [cv2.IMWRITE_JPEG_QUALITY, int(self.cfg["stream"]["jpeg_quality"])])
        data = buf.tobytes() if ok else frame.jpeg
        with self._jpeg_lock:
            self._jpeg_cache = (*key, data)
        return data

    async def handle_stream(self, request: web.Request) -> web.StreamResponse:
        resp = web.StreamResponse(headers={
            "Content-Type": f"multipart/x-mixed-replace; boundary={BOUNDARY}",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Access-Control-Allow-Origin": "*",
            "Connection": "close",
        })
        await resp.prepare(request)
        min_period = 1.0 / max(1.0, float(self.cfg["stream"]["max_fps"]))
        last_id, last_sent = 0, 0.0
        try:
            while True:
                frame = await self.hub.wait_newer_async(last_id, timeout=2.0)
                if frame is None:
                    continue
                last_id = frame.id
                now = time.monotonic()
                if now - last_sent < min_period:
                    continue
                last_sent = now
                jpeg = await asyncio.to_thread(self._jpeg_for, frame)
                # write() waits for the socket to drain, so a slow phone simply
                # skips frames instead of building up a delay
                await resp.write(
                    f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                    f"Content-Length: {len(jpeg)}\r\n\r\n".encode() + jpeg + b"\r\n")
        except (ConnectionResetError, asyncio.CancelledError, RuntimeError):
            pass
        return resp

    async def handle_snapshot(self, request: web.Request) -> web.Response:
        frame = self.hub.latest()
        if frame is None:
            return web.Response(status=503, text="no camera frame yet")
        jpeg = await asyncio.to_thread(self._jpeg_for, frame)
        return web.Response(body=jpeg, content_type="image/jpeg",
                            headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})

    async def handle_health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, **self.telemetry_payload()},
                                 headers={"Access-Control-Allow-Origin": "*"})

    async def handle_index(self, request: web.Request) -> web.Response:
        return web.Response(text=INDEX_HTML, content_type="text/html")


INDEX_HTML = """<!doctype html><html><head><meta name=viewport content="width=device-width">
<title>AgriCar</title><style>body{background:#0f172a;color:#e2e8f0;font:14px monospace;margin:16px}
img{width:100%;max-width:800px;border-radius:8px;background:#000}pre{white-space:pre-wrap}</style></head>
<body><h3>AgriCar</h3><img src="/stream.mjpg"><p>Arrow keys drive, space stops.</p>
<pre id=t>connecting...</pre><pre id=d></pre><script>
const ws=new WebSocket(`ws://${location.host}/ws`);const k={};
ws.onmessage=e=>{const m=JSON.parse(e.data);
 if(m.type==='telemetry')t.textContent=JSON.stringify(m.data,null,1);
 if(m.type==='detections')d.textContent=m.data.items.map(i=>`${i.category}: ${i.label} ${(i.score*100|0)}%`).join('\\n')};
onkeydown=e=>{k[e.key]=1;if(e.key===' ')ws.send('{"type":"stop"}')};onkeyup=e=>{k[e.key]=0};
setInterval(()=>{const s=(k.ArrowUp?1:0)-(k.ArrowDown?1:0),t=(k.ArrowRight?1:0)-(k.ArrowLeft?1:0);
 if(ws.readyState===1&&(s||t))ws.send(JSON.stringify({speed:s*.6,turn:t*.5,hold:true}))},100);
</script></body></html>"""
