"""Configuration loading: defaults, overlaid by config.yaml, overlaid by env vars."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "server": {"host": "0.0.0.0", "port": 5000, "robot_name": "AgriCar"},
    "camera": {
        "url": "http://192.168.1.60:81/stream",
        "reconnect_delay_s": 1.0,
        "read_timeout_s": 5.0,
    },
    "stream": {"overlay": True, "jpeg_quality": 75, "max_fps": 30},
    "detector": {
        "backend": "none",
        "model": "models/model.tflite",
        "labels": "models/labels.txt",
        "threshold": 0.5,
        "max_fps": 10,
        "threads": 4,
        "categories": {
            "healthy": ["healthy"],
            "pest": [
                "aphid", "beetle", "caterpillar", "mite", "whitefly", "worm",
                "locust", "grasshopper", "bug", "pest", "armyworm",
            ],
            "disease": [
                "blight", "rust", "spot", "mildew", "rot", "mosaic", "virus",
                "scab", "wilt", "mold", "disease", "curl", "bacterial",
            ],
        },
    },
    "motors": {
        "driver": "gpio",
        "left": {"forward": 17, "backward": 27, "enable": 12},
        "right": {"forward": 23, "backward": 24, "enable": 13},
        "invert_left": False,
        "invert_right": False,
        "max_speed": 0.8,
        "max_accel": 4.0,
        "watchdog_s": 0.5,
    },
    "autonomous": {
        "crawl_speed": 0.25,
        "pause_on_detection_s": 3.0,
        "pause_categories": ["pest", "disease"],
    },
    "recording": {"directory": "recordings", "fps": 15},
}

# Environment overrides for the settings people change most.
ENV_MAP = {
    "ROBOT_PORT": ("server", "port", int),
    "ROBOT_CAMERA_URL": ("camera", "url", str),
    "ROBOT_DETECTOR": ("detector", "backend", str),
    "ROBOT_MODEL": ("detector", "model", str),
    "ROBOT_LABELS": ("detector", "labels", str),
    "ROBOT_MOTOR_DRIVER": ("motors", "driver", str),
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: str | os.PathLike | None = None) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULTS)
    if path and Path(path).exists():
        import yaml  # imported lazily so tests don't need PyYAML

        with open(path, "r", encoding="utf-8") as fh:
            cfg = _merge(cfg, yaml.safe_load(fh) or {})
    for env, (section, key, cast) in ENV_MAP.items():
        if env in os.environ:
            cfg[section][key] = cast(os.environ[env])
    return cfg
