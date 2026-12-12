"""Differential (skid-steer) drive for the 4-wheel car.

The two left wheels share one H-bridge channel and the two right wheels the
other. A control loop at 50 Hz applies acceleration limits and a dead-man
watchdog: if the app stops sending drive commands (phone locked, Wi-Fi drop,
app crash) the car stops on its own within `watchdog_s`.
"""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("motors")


def clamp(v: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def arcade_to_tank(speed: float, turn: float) -> tuple[float, float]:
    """speed: +forward/-back, turn: +right/-left, both -1..1 -> (left, right)."""
    speed, turn = clamp(speed), clamp(turn)
    left, right = speed + turn, speed - turn
    biggest = max(1.0, abs(left), abs(right))
    return left / biggest, right / biggest


def step_towards(current: float, target: float, max_delta: float) -> float:
    if target > current:
        return min(target, current + max_delta)
    return max(target, current - max_delta)


class MockMotor:
    def __init__(self, name: str) -> None:
        self.name = name
        self.value = 0.0

    def set(self, v: float) -> None:
        self.value = v

    def close(self) -> None:
        self.value = 0.0


class GpioMotor:
    def __init__(self, pins: dict) -> None:
        from gpiozero import Motor  # type: ignore

        self._m = Motor(forward=pins["forward"], backward=pins["backward"],
                        enable=pins.get("enable"), pwm=True)
        self.value = 0.0

    def set(self, v: float) -> None:
        self.value = v
        if v > 0:
            self._m.forward(v)
        elif v < 0:
            self._m.backward(-v)
        else:
            self._m.stop()

    def close(self) -> None:
        self._m.stop()
        self._m.close()


class DriveController:
    LOOP_HZ = 50

    def __init__(self, cfg: dict) -> None:
        self.max_speed = float(cfg.get("max_speed", 0.8))
        self.max_accel = float(cfg.get("max_accel", 4.0))
        self.watchdog_s = float(cfg.get("watchdog_s", 0.5))
        self.invert_left = bool(cfg.get("invert_left", False))
        self.invert_right = bool(cfg.get("invert_right", False))

        driver = (cfg.get("driver") or "gpio").lower()
        if driver == "gpio":
            try:
                self.left = GpioMotor(cfg["left"])
                self.right = GpioMotor(cfg["right"])
                log.info("GPIO motor driver ready")
            except Exception as exc:
                log.warning("GPIO unavailable (%s); using mock motors", exc)
                driver = "mock"
        if driver == "mock":
            self.left, self.right = MockMotor("left"), MockMotor("right")
        self.driver = driver

        self._lock = threading.Lock()
        self._target = (0.0, 0.0)
        self._current = (0.0, 0.0)
        self._last_cmd = 0.0
        self._estopped = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="drive", daemon=True)

    # -- commands -------------------------------------------------------------
    def drive(self, speed: float, turn: float) -> None:
        self.tank(*arcade_to_tank(speed, turn))

    def tank(self, left: float, right: float) -> None:
        with self._lock:
            self._estopped = False
            self._target = (clamp(left), clamp(right))
            self._last_cmd = time.monotonic()

    def keepalive(self) -> None:
        """Refresh the watchdog without changing the target (autonomous mode)."""
        with self._lock:
            self._last_cmd = time.monotonic()

    def stop(self, emergency: bool = False) -> None:
        with self._lock:
            self._target = (0.0, 0.0)
            if emergency:
                # skip the ramp: cut power immediately
                self._estopped = True
                self._current = (0.0, 0.0)
                self._apply(0.0, 0.0)

    @property
    def state(self) -> dict:
        l, r = self._current
        return {"left": round(l, 2), "right": round(r, 2), "driver": self.driver,
                "estop": self._estopped}

    # -- loop -------------------------------------------------------------------
    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1)
        self._apply(0.0, 0.0)
        self.left.close()
        self.right.close()

    def _apply(self, left: float, right: float) -> None:
        l = -left if self.invert_left else left
        r = -right if self.invert_right else right
        self.left.set(l * self.max_speed)
        self.right.set(r * self.max_speed)

    def _loop(self) -> None:
        period = 1.0 / self.LOOP_HZ
        max_delta = self.max_accel * period
        while not self._stop.is_set():
            with self._lock:
                if time.monotonic() - self._last_cmd > self.watchdog_s:
                    self._target = (0.0, 0.0)
                tl, tr = self._target
                cl, cr = self._current
                # braking is allowed to happen 3x faster than accelerating
                def ramp(c, t):
                    delta = max_delta * (3.0 if abs(t) < abs(c) else 1.0)
                    return step_towards(c, t, delta)
                nl, nr = ramp(cl, tl), ramp(cr, tr)
                changed = (nl, nr) != self._current
                self._current = (nl, nr)
            if changed:
                self._apply(nl, nr)
            self._stop.wait(period)
