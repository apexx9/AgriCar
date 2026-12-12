# AgriCar Raspberry Pi server

This runs on the Raspberry Pi. It pulls video from the ESP32-CAM (`../esp32`), runs the pest and disease model, drives the motors, and serves video and controls to the phone app (`../mobile`). It needs Raspberry Pi OS Bookworm and Python 3.11 or newer, and works on a Pi 4 or Pi 5.

## Install

```bash
bash ~/AgriCar/raspberry-pi/scripts/install.sh            # creates .venv, installs deps, makes config.yaml
nano ~/AgriCar/raspberry-pi/config.yaml                   # camera.url = your ESP32's /stream URL, motor pins, detector
cd ~/AgriCar/raspberry-pi && . .venv/bin/activate
python -m robot_server
```

To install by hand instead: `python3 -m venv --system-site-packages .venv && . .venv/bin/activate && pip install -r requirements.txt && cp config.example.yaml config.yaml`. The `--system-site-packages` flag gives the venv the preinstalled gpiozero/lgpio.

| URL | What |
|---|---|
| `http://<pi>:5000/` | browser test page with video, telemetry and arrow-key driving |
| `ws://<pi>:5000/ws` | app control channel |
| `http://<pi>:5000/stream.mjpg` | video with detection overlay |
| `http://<pi>:5000/snapshot.jpg` | one frame |
| `http://<pi>:5000/health` | JSON status |

Useful flags: `--camera test` (synthetic video), `--mock-motors`, `--detector yolo --model models/best_ncnn_model`, and `-v`.

## Run on boot

```bash
bash scripts/install.sh --service      # fills in your user and path, then enables the service
journalctl -u robot-server -f
```
To set it up by hand, copy `systemd/robot-server.service` to `/etc/systemd/system/`, edit `User=` and the paths, then run `sudo systemctl enable --now robot-server`.

## Adding the model

The server runs fine with `detector.backend: none` (video and controls only). Then add one of these:

**YOLO detector (best choice on a Pi 5).** It draws boxes around each pest or lesion.
```bash
pip install ultralytics          # or: bash scripts/install.sh yolo
# Train on a pest / leaf-disease dataset (e.g. from Roboflow Universe) on a PC, then:
yolo export model=best.pt format=ncnn imgsz=320
# copy best_ncnn_model/ to raspberry-pi/models/
```
```yaml
detector: {backend: yolo, model: models/best_ncnn_model, threshold: 0.45}
```

**TFLite classifier (lightest, fine on a Pi 4).** It labels the whole frame, for example "Tomato___Early_blight". It works with PlantVillage-style models.
```bash
pip install tflite-runtime     # or: bash scripts/install.sh tflite / pip install ai-edge-litert
```
```yaml
detector: {backend: tflite, model: models/plant_disease.tflite, labels: models/labels.txt}
```
SSD-style TFLite detectors (4 output tensors) are recognised automatically.

Each label is sorted into **pest / disease / healthy / other** by matching keywords from `detector.categories`. Add your dataset's class names there if they don't match. The app colours each category differently, and autonomous mode pauses on pests and disease.

## Tests

```bash
pip install pytest && python -m pytest -q      # settings live in pyproject.toml
```
These cover the MJPEG parser, the protocol, motor mixing, the watchdog and ramp, label categories and the frame hub. None of them need hardware.

## Code map

| File | Job |
|---|---|
| `robot_server/camera.py` | low-latency MJPEG reader (plus a test-pattern camera) |
| `robot_server/frames.py` | latest-frame hub shared by all threads |
| `robot_server/detector.py` | ML thread and the none / TFLite / YOLO backends |
| `robot_server/overlay.py` | draws boxes and labels |
| `robot_server/motors.py` | skid-steer mixing, ramping, watchdog, GPIO driver |
| `robot_server/protocol.py` | parses app messages |
| `robot_server/server.py` | aiohttp routes, WebSocket, MJPEG, autonomous loop |
| `robot_server/recorder.py` | MP4 plus a detections CSV |
| `robot_server/telemetry.py` | CPU temperature and load, uptime, battery hook |
| `config.example.yaml` | every setting, with its default |
| `scripts/install.sh` | venv, dependencies, config file, systemd service |
