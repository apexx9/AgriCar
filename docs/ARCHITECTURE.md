# Architecture

## Data flow and threads

```
ESP32-CAM ──HTTP MJPEG──▶ CameraReader thread ──▶ FrameHub (latest frame only)
                                                     │        │          │
                                    DetectorWorker ◀─┘        │          └─▶ Recorder thread (optional MP4 + CSV)
                                    thread (ML, ≤10 fps)      │
                                          │ results           ▼
                                          └──────────▶ aiohttp event loop
                                                       ├─ /stream.mjpg  per-client MJPEG writer
                                                       ├─ /ws           commands in, telemetry/detections out
                                                       └─ DriveController thread (50 Hz ramp + watchdog) ─▶ GPIO
```

There are no frame queues anywhere. Every consumer takes the newest frame and skips anything it was too slow to see. This keeps latency from building up over time.

## Why MJPEG instead of ffmpeg + HTTP

The ESP32's camera sensor already outputs JPEG in hardware, so MJPEG costs the ESP32 nothing. On the Pi:

* `ffmpeg` and `cv2.VideoCapture` buffer several frames internally, which adds roughly 200–500 ms of delay. `raspberry-pi/robot_server/camera.py` splits the byte stream on JPEG start and end markers itself, so each frame is published as soon as its last byte arrives.
* When nothing has been detected, frames go to the app unchanged, with no decode or re-encode. When there are fresh detections, the frame is decoded once, the boxes are drawn and it's encoded once, and that result is shared by every viewer.
* A slow phone just receives fewer frames. The socket write waits for the phone, so no backlog builds up.

### Latency budget (VGA, typical home Wi-Fi)

| Stage | Typical |
|---|---|
| Sensor capture + JPEG (ESP32) | 30–50 ms |
| ESP32 → Pi Wi-Fi | 10–30 ms |
| Overlay re-encode on the Pi (only with detections) | 5–10 ms |
| Pi → phone + WebView decode | 20–40 ms |
| **Glass to glass** | **≈ 70–130 ms** |
| Control: tap → motor PWM | ≈ 10–30 ms (WebSocket + 20 ms loop) |

To lower latency further, use `FRAMESIZE_QVGA` in the sketch, keep the ESP32 and the Pi close to the access point, or run the Pi as the access point.

## WebSocket protocol (`ws://<pi>:5000/ws`)

App → Pi

| Message | Meaning |
|---|---|
| `{"speed":0.5,"turn":-0.2,"hold":true}` | drive. The app repeats it every 100 ms while a direction is held, and `hold:false` stops. |
| `{"type":"tank","left":0.4,"right":0.6}` | direct wheel speeds |
| `{"type":"stop"}` | emergency stop: cuts power at once and cancels autonomous mode |
| `{"type":"mode","mode":"AUTONOMOUS"\|"MANUAL"}` | scan mode on or off |
| `{"type":"record","action":"start"\|"stop"}` | record on the Pi (`raspberry-pi/recordings/`) |
| `{"type":"detector","enabled":false}` | pause or resume the model |
| `{"type":"ping","t":<ms>}` | latency probe, sent every 2 s |

Pi → App: `welcome` (robot info and features), `telemetry` (1 Hz), `detections` (at the model's rate), `status`, `pong`, `error`. The TypeScript types are in `mobile/constants/socket.ts`, and the parser is in `raspberry-pi/robot_server/protocol.py`.

## Safety behaviour

* **Dead-man watchdog:** the motors stop if no drive command arrives for 0.5 s. This covers a locked phone, a Wi-Fi drop or an app crash.
* **Acceleration limit:** speed changes are ramped, and braking ramps three times faster than acceleration. Emergency stop skips the ramp.
* **Autonomous mode** crawls forward at `crawl_speed` and pauses when it sees a pest or disease. It turns off when the app disconnects or goes quiet for 3 s, when you touch the D-pad, or when you press STOP. It has no obstacle sensing, so supervise it.
* Motors stop when the last app disconnects.

## Wiring (default pins, BCM numbering)

| H-bridge (L298N / TB6612) | Pi GPIO |
|---|---|
| ENA (left PWM) | 12 |
| IN1 / IN2 (left) | 17 / 27 |
| ENB (right PWM) | 13 |
| IN3 / IN4 (right) | 23 / 24 |
| GND | any GND (common ground with the motor battery) |

Wire the two left motors in parallel on channel A and the two right motors on channel B. If one side runs backwards, set `invert_left` or `invert_right` in `config.yaml`. Never power the motors from the Pi's 5 V pin.
