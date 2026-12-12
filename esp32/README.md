# AgriCar ESP32-CAM camera firmware

This sketch only captures frames: it streams hardware JPEG frames to the Raspberry Pi. It doesn't drive the motors; the Pi does that.

## Flash with the Arduino IDE

1. In the Arduino IDE, install **esp32 by Espressif** (Boards Manager, version 2.x or 3.x).
2. Copy `esp32_cam_stream/secrets.example.h` to `esp32_cam_stream/secrets.h` and fill in your Wi-Fi details. A static IP is recommended.
3. Select **Tools → Board → AI Thinker ESP32-CAM** and set **PSRAM: Enabled**.
4. Connect through an FTDI adapter (GPIO0 to GND while flashing), upload, then remove the GPIO0 jumper and reset.
5. The serial monitor at 115200 baud shows `Camera ready: http://<ip>:81/stream`. Put that URL in `raspberry-pi/config.yaml` as `camera.url`.

## Flash with PlatformIO

```bash
cd esp32
cp esp32_cam_stream/secrets.example.h esp32_cam_stream/secrets.h   # add your Wi-Fi details
pio run -t upload        # hold GPIO0 to GND while it connects, if your board needs it
pio device monitor
```
`platformio.ini` builds the same `esp32_cam_stream/` sketch, so the two methods stay in sync.

## Files

| File | |
|---|---|
| `esp32_cam_stream/esp32_cam_stream.ino` | camera setup, Wi-Fi, MJPEG HTTP server |
| `esp32_cam_stream/camera_pins.h` | AI Thinker pin map (change it for other boards) |
| `esp32_cam_stream/secrets.example.h` | Wi-Fi and static-IP template. Copy it to `secrets.h`, which git ignores |
| `platformio.ini` | PlatformIO build settings |

## Endpoints (port 81)

| Path | |
|---|---|
| `/stream` | MJPEG (what the Pi reads) |
| `/capture` | a single JPEG |
| `/status` | JSON: fps, framesize, quality, RSSI |
| `/control?framesize=5&quality=12&flash=1` | change settings live (5 = QVGA, 8 = VGA) |

## Tips for low latency

* Wi-Fi sleep is turned off (`WiFi.setSleep(false)`) and the camera uses `CAMERA_GRAB_LATEST`, so frames never queue.
* QVGA (320×240) roughly doubles the frame rate if your model runs at 320 px anyway.
* Power the board from a solid 5 V / 2 A supply. Brown-outs cause random resets and stream drops.
* If the image is upside down, uncomment `set_vflip` / `set_hmirror` in `init_camera()`.
