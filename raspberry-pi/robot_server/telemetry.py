"""Pi health readings for the app's status panel (no extra dependencies)."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Optional

_BOOT = time.monotonic()


def cpu_temp_c() -> Optional[float]:
    p = Path("/sys/class/thermal/thermal_zone0/temp")
    try:
        return round(int(p.read_text().strip()) / 1000.0, 1)
    except (OSError, ValueError):
        return None


class CpuLoad:
    """CPU usage % from /proc/stat deltas between calls."""

    def __init__(self) -> None:
        self._prev = self._read()

    @staticmethod
    def _read() -> Optional[tuple[int, int]]:
        try:
            fields = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
        except (OSError, ValueError):
            return None
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
        return idle, sum(fields)

    def percent(self) -> Optional[float]:
        cur = self._read()
        prev, self._prev = self._prev, cur
        if cur is None or prev is None or cur[1] == prev[1]:
            return None
        idle = cur[0] - prev[0]
        total = cur[1] - prev[1]
        return round(100.0 * (1 - idle / total), 1)


def uptime_s() -> int:
    try:
        return int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        return int(time.monotonic() - _BOOT)


def battery_percent() -> Optional[float]:
    """Hook for a battery monitor (INA219, ADS1115 + divider, UPS HAT...).

    Returns None until wired up; the app shows "--" in that case. Example for
    an env-provided reading: ROBOT_BATTERY_FILE=/run/battery_pct
    """
    path = os.environ.get("ROBOT_BATTERY_FILE")
    if path:
        try:
            return round(float(Path(path).read_text().strip()), 1)
        except (OSError, ValueError):
            return None
    return None
