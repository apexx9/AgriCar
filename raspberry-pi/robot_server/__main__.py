"""Entry point:  python -m robot_server --config config.yaml"""

from __future__ import annotations

import argparse
import logging

from .config import load_config


def main() -> None:
    ap = argparse.ArgumentParser(description="Crop-inspection robot server (Raspberry Pi)")
    ap.add_argument("--config", default="config.yaml", help="path to config.yaml")
    ap.add_argument("--camera", help="ESP32 stream URL, or 'test' for a synthetic feed")
    ap.add_argument("--port", type=int, help="HTTP/WebSocket port (default 5000)")
    ap.add_argument("--mock-motors", action="store_true", help="don't touch GPIO")
    ap.add_argument("--detector", choices=["none", "tflite", "yolo"])
    ap.add_argument("--model", help="model path for the detector")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    cfg = load_config(args.config)
    if args.camera:
        cfg["camera"]["url"] = args.camera
    if args.port:
        cfg["server"]["port"] = args.port
    if args.mock_motors:
        cfg["motors"]["driver"] = "mock"
    if args.detector:
        cfg["detector"]["backend"] = args.detector
    if args.model:
        cfg["detector"]["model"] = args.model

    from aiohttp import web

    from .server import RobotServer

    server = RobotServer(cfg)
    web.run_app(server.build_app(), host=cfg["server"]["host"], port=int(cfg["server"]["port"]),
                access_log=None, print=None)


if __name__ == "__main__":
    main()
