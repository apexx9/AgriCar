# AgriCar

AgriCar is a four-wheel field robot that finds crop pests and plant disease in real time. An ESP32-CAM on the car captures video. A Raspberry Pi runs the detection model, drives the wheels and streams the annotated video to a phone app, which you use to watch the feed and drive the car with low latency.

```
 ┌──────────────┐  MJPEG over HTTP  ┌───────────────────────────┐  WebSocket /ws: controls,  ┌─────────────┐
 │  ESP32-CAM   │ ────────────────▶ │       Raspberry Pi        │  telemetry, detections     │ Phone app   │
 │  (esp32/)    │    :81/stream     │     (raspberry-pi/)       │ ◀────────────────────────▶ │ (mobile/)   │
 │ captures     │                   │ • pest/disease detection  │  HTTP /stream.mjpg: video  │ live video, │
 │ frames only  │                   │ • boxes drawn on video    │ ─────────────────────────▶ │ detections, │
 └──────────────┘                   │ • motor control + safety  │                            │ driving     │
                                    └─────────────┬─────────────┘                            └─────────────┘
                                                  │ GPIO PWM
                                         ┌────────▼────────┐
                                         │ H-bridge driver │──▶ 4 DC motors (left pair / right pair)
                                         └─────────────────┘
```

## Features

- **Live video with low delay.** The camera always sends its newest frame and nothing queues along the way, so video typically reaches the phone in about 70–130 ms.
- **Real-time detection.** The model runs alongside the video and never holds it up. Results are colour-coded as pest, disease or healthy, both on the video and in a panel in the app.
- **Low-latency driving.** The D-pad sends drive commands over a WebSocket every 100 ms while you hold a direction.
- **Safety stops.** The motors stop on their own within 0.5 s if the app goes quiet. Speed changes are smoothed, and the emergency stop cuts power at once.
- **Autonomous scan mode.** The car crawls slowly along a crop row and pauses whenever it finds a pest or disease.
- **Recording on the Pi.** It saves an MP4 of the run, plus a CSV of every detection.
- **Live telemetry.** The app shows the Pi's CPU temperature and load, camera and model frame rates, motor output and round-trip latency.

## Repository layout

```
AgriCar/
├── mobile/           Phone app (Expo / React Native, TypeScript)
│   ├── app/              screens: welcome, control, settings, help
│   ├── components/       UI; robot-control/ holds the control-screen parts
│   ├── context/          ConnectionContext: WebSocket, telemetry, detections
│   ├── constants/        robot profiles and protocol types (socket.ts)
│   └── scripts/          test-pi-server.js and older WebSocket test scripts
├── esp32/            ESP32-CAM camera firmware (Arduino IDE or PlatformIO)
│   └── esp32_cam_stream/
├── raspberry-pi/     Pi server (Python): video, ML, motors, WebSocket
│   ├── robot_server/     the server package
│   ├── tests/            hardware-free tests (pytest)
│   ├── systemd/          start-on-boot service
│   └── scripts/          install.sh
└── docs/
    ├── ARCHITECTURE.md   data flow, protocol, latency budget, wiring
    └── legacy/           notes from the old direct-to-ESP32 setup
```

Each module has its own README with full details:
[mobile](mobile/README.md) · [esp32](esp32/README.md) · [raspberry-pi](raspberry-pi/README.md)

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 4 or 5 | Pi 5 recommended for YOLO models |
| ESP32-CAM (AI Thinker, OV2640) | needs a 5 V / 2 A supply; flash it with an FTDI adapter |
| Dual H-bridge (L298N or TB6612FNG) | the two left motors share channel A, the two right motors channel B |
| 4 × DC gear motors on a 4WD chassis | skid steering |
| Batteries | a separate pack for the motors, and a 5 V regulator or power bank for the Pi; join their grounds |
| Phone | Android or iOS, on the same Wi-Fi network as the robot |

The default GPIO pins and the wiring table are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#wiring-default-pins-bcm-numbering).

## Getting started

Put all three devices on the same Wi-Fi network. Fixed IP addresses for the ESP32 and the Pi make this easier.

### 1. Camera (ESP32-CAM)

```bash
cd esp32
cp esp32_cam_stream/secrets.example.h esp32_cam_stream/secrets.h   # add your Wi-Fi details
pio run -t upload && pio device monitor                            # or use the Arduino IDE
```
The serial monitor prints `Camera ready: http://<cam-ip>:81/stream`.

### 2. Robot server (Raspberry Pi)

```bash
git clone <this repo> ~/AgriCar
bash ~/AgriCar/raspberry-pi/scripts/install.sh            # add "yolo" or "tflite" for a model
nano ~/AgriCar/raspberry-pi/config.yaml                   # camera.url, motor pins, detector
cd ~/AgriCar/raspberry-pi && . .venv/bin/activate && python -m robot_server
```
Open `http://<pi-ip>:5000/` in a browser. You should see the video, and the arrow keys should drive the car. Keep the wheels off the ground the first time. When everything works, run `install.sh --service` to start the server on boot.

### 3. Phone app

```bash
cd mobile
npm install
npx expo start
```
Enter the Pi's IP address on the welcome screen. The app connects to `ws://<pi-ip>:5000/ws` and opens on the live video.

### No hardware yet?

Start the Pi server on your computer with a test-pattern camera and simulated motors:
```bash
cd raspberry-pi && pip install -r requirements.txt
python -m robot_server --camera test --mock-motors
```
Then point the app at your computer's IP. `npm run test:pi -- <ip>` (run from `mobile/`) checks the controls and video from the command line.

## Detection model

The server starts without a model, and video and driving still work. To turn on detection, train or download a pest/leaf-disease model and set it in `raspberry-pi/config.yaml`:

- **YOLO** (Ultralytics, exported to NCNN): draws a box around each pest or lesion. Best on a Pi 5.
- **TFLite classifier** (for example a PlantVillage model): labels the whole frame. Light enough for a Pi 4.

Each label is sorted into pest, disease or healthy by keyword. See [raspberry-pi/README.md](raspberry-pi/README.md#adding-the-model).

## How the pieces talk

| Link | Transport | Content |
|---|---|---|
| ESP32 → Pi | HTTP MJPEG, port 81 `/stream` | camera frames |
| Pi → app | HTTP MJPEG, port 5000 `/stream.mjpg` | video with detection boxes |
| app ↔ Pi | WebSocket, port 5000 `/ws` | drive commands, mode, recording ↔ telemetry, detections, latency pings |

The full message list is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#websocket-protocol-wspi5000ws).

## Development

| Task | Command |
|---|---|
| Run the app | `cd mobile && npx expo start` |
| Lint the app | `cd mobile && npm run lint` |
| Pi server tests | `cd raspberry-pi && python -m pytest` |
| Pi server with simulated hardware | `cd mobile && npm run pi:dev` |
| Check a running robot | `cd mobile && npm run test:pi -- <pi-ip>` |
| Build the firmware | `cd esp32 && pio run` |

## Troubleshooting

- **The app can't connect.** Make sure the phone and the Pi are on the same network. Open `http://<pi-ip>:5000/health` in the phone's browser, and check that port 5000 isn't blocked.
- **The app shows "Video offline".** Check that `camera.url` in `config.yaml` opens in a browser. Also check the ESP32's power supply: brown-outs make it reset.
- **Video lags.** Switch the ESP32 to QVGA, move closer to the access point, or lower `detector.max_fps`.
- **One side of the car drives backwards.** Set `invert_left` or `invert_right` in `config.yaml`.
- **An Android release build can't connect but Expo Go can.** Run `npx expo install expo-build-properties`. It allows plain `ws://` and `http://` connections, and the app config already uses it.
