"""WebSocket message protocol between the phone app and the Pi.

App -> Pi
  {"speed": 0.5, "turn": -0.2, "hold": true}          drive (sent every 100 ms while held)
  {"type": "drive", "speed": .., "turn": .., "hold": ..}  same, typed form
  {"type": "tank", "left": 0.4, "right": 0.6}          direct wheel speeds
  {"type": "joystick", "left": .., "right": ..}         legacy alias of tank
  {"type": "stop"}                                      emergency stop
  {"type": "mode", "mode": "MANUAL" | "AUTONOMOUS"}
  {"type": "record", "action": "start" | "stop"}
  {"type": "detector", "enabled": true | false}
  {"type": "ping", "t": <client ms>}

Pi -> App
  {"type": "welcome", "message": .., "robot": {...}}
  {"type": "telemetry", "data": {...}}                  1 Hz
  {"type": "detections", "data": {...}}                 at model rate
  {"type": "status", "data": "..."}                     acks / state changes
  {"type": "pong", "t": <echoed client ms>}
  {"type": "error", "message": ".."}
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class Command:
    kind: str  # drive | tank | stop | mode | record | detector | ping | unknown
    speed: float = 0.0
    turn: float = 0.0
    left: float = 0.0
    right: float = 0.0
    hold: bool = True
    value: Optional[Any] = None


def _num(msg: dict, key: str) -> float:
    try:
        v = float(msg.get(key, 0.0))
    except (TypeError, ValueError):
        return 0.0
    if v != v:  # NaN
        return 0.0
    return max(-1.0, min(1.0, v))


def parse_message(msg: Any) -> Command:
    if not isinstance(msg, dict):
        return Command("unknown")
    mtype = msg.get("type")

    if mtype in (None, "drive") and ("speed" in msg or "turn" in msg):
        return Command("drive", speed=_num(msg, "speed"), turn=_num(msg, "turn"),
                       hold=bool(msg.get("hold", True)))
    if mtype in ("tank", "joystick"):
        return Command("tank", left=_num(msg, "left"), right=_num(msg, "right"))
    if mtype == "stop":
        return Command("stop")
    if mtype == "mode":
        mode = str(msg.get("mode", "")).upper()
        return Command("mode", value=mode if mode in ("MANUAL", "AUTONOMOUS") else None)
    if mtype == "record":
        action = msg.get("action")
        return Command("record", value=action if action in ("start", "stop") else None)
    if mtype == "detector":
        return Command("detector", value=bool(msg.get("enabled", True)))
    if mtype == "ping":
        return Command("ping", value=msg.get("t"))
    if "command" in msg:  # old free-text commands from the app's sendCommand()
        text = str(msg["command"]).lower()
        presets = {"forward": (0.6, 0.0), "backward": (-0.6, 0.0),
                   "left": (0.0, -0.6), "right": (0.0, 0.6)}
        if text == "stop":
            return Command("stop")
        if text in presets:
            s, t = presets[text]
            return Command("drive", speed=s, turn=t, hold=True)
    return Command("unknown")
