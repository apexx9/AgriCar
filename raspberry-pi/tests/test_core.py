"""Tests for the parts that don't need hardware or network: run `pytest`."""

import time

import pytest

from robot_server.camera import MjpegParser
from robot_server.config import load_config
from robot_server.detector import categorize, load_labels
from robot_server.frames import FrameHub
from robot_server.motors import DriveController, arcade_to_tank
from robot_server.protocol import parse_message

JPEG_A = b"\xff\xd8" + b"A" * 50 + b"\xff\xd9"
JPEG_B = b"\xff\xd8" + b"B" * 70 + b"\xff\xd9"


def test_mjpeg_parser_split_across_chunks():
    stream = (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + JPEG_A +
              b"\r\n--frame\r\nContent-Type: image/jpeg\r\n\r\n" + JPEG_B + b"\r\n")
    p = MjpegParser()
    out = []
    for i in range(0, len(stream), 7):  # tiny chunks, markers get split
        out += p.feed(stream[i:i + 7])
    assert out == [JPEG_A, JPEG_B]


def test_protocol_app_formats():
    c = parse_message({"speed": 0.5, "turn": -0.25, "hold": True})
    assert (c.kind, c.speed, c.turn, c.hold) == ("drive", 0.5, -0.25, True)
    assert parse_message({"speed": 0, "turn": 0, "hold": False}).hold is False
    assert parse_message({"type": "tank", "left": 2, "right": -3}).left == 1.0
    assert parse_message({"type": "joystick", "left": 0.1, "right": 0.2}).kind == "tank"
    assert parse_message({"type": "stop"}).kind == "stop"
    assert parse_message({"type": "mode", "mode": "autonomous"}).value == "AUTONOMOUS"
    assert parse_message({"type": "mode", "mode": "bogus"}).value is None
    assert parse_message({"type": "record", "action": "start"}).value == "start"
    assert parse_message({"type": "ping", "t": 123}).value == 123
    assert parse_message({"speed": "nan"}).speed == 0.0
    assert parse_message({"command": "forward"}).kind == "drive"
    assert parse_message("junk").kind == "unknown"


def test_arcade_mixing():
    assert arcade_to_tank(1, 0) == (1, 1)
    assert arcade_to_tank(0, 1) == (1, -1)  # spin right
    left, right = arcade_to_tank(1, 1)
    assert left == 1 and right == 0
    assert arcade_to_tank(-0.5, 0) == (-0.5, -0.5)


def test_drive_watchdog_stops_car():
    d = DriveController({"driver": "mock", "watchdog_s": 0.15, "max_accel": 100, "max_speed": 1})
    d.start()
    try:
        d.drive(0.8, 0)
        time.sleep(0.08)
        assert d.left.value > 0.5
        time.sleep(0.3)  # no more commands -> watchdog
        assert d.left.value == 0 and d.right.value == 0
    finally:
        d.close()


def test_drive_ramp_and_estop():
    d = DriveController({"driver": "mock", "watchdog_s": 5, "max_accel": 2.0, "max_speed": 1})
    d.start()
    try:
        d.drive(1, 0)
        time.sleep(0.1)
        assert 0 < d.left.value < 0.5  # ramping, not jumping
        d.stop(emergency=True)
        assert d.left.value == 0  # immediate
    finally:
        d.close()


def test_categorize_labels(tmp_path):
    cats = load_config(None)["detector"]["categories"]
    assert categorize("Tomato___Early_blight", cats) == "disease"
    assert categorize("Tomato___healthy", cats) == "healthy"
    assert categorize("fall armyworm", cats) == "pest"
    assert categorize("Aphids", cats) == "pest"
    assert categorize("leaf", cats) == "other"
    f = tmp_path / "labels.txt"
    f.write_text("0 aphid\n1: leaf rust\nhealthy\n\n")
    assert load_labels(str(f)) == ["aphid", "leaf rust", "healthy"]


def test_frame_hub_latest_only():
    hub = FrameHub()
    hub.publish(JPEG_A)
    hub.publish(JPEG_B)
    f = hub.wait_newer(0, timeout=0.1)
    assert f.jpeg == JPEG_B and f.id == 2  # older frame skipped, not queued
    assert hub.wait_newer(2, timeout=0.05) is None


def test_overlay_draws_without_mutating():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from robot_server.detector import Detection, DetectionResult
    from robot_server.overlay import draw

    img = np.zeros((120, 160, 3), np.uint8)
    res = DetectionResult(1, time.time(), 5.0, [
        Detection("aphid", 0.9, "pest", [0.1, 0.1, 0.5, 0.5]),
        Detection("Leaf rust", 0.7, "disease", None),
    ])
    out = draw(img, res)
    assert img.sum() == 0 and out.sum() > 0
