# AgriCar mobile app

This is the Expo / React Native app for driving AgriCar and watching its camera. It connects to the Raspberry Pi server in `../raspberry-pi`.

## Run

```bash
npm install
npx expo start          # press a (Android) or i (iOS), or scan the QR code with Expo Go
```

On the welcome screen, enter the Pi's IP address. The default **Raspberry Pi Robot** profile connects to `ws://<ip>:5000/ws`, and the control screen opens on the live video from `http://<ip>:5000/stream.mjpg`.

## Screens

| Screen | File | |
|---|---|---|
| Welcome / connect | `app/(controller)/index.tsx` | IP entry, recent robots |
| Control | `app/(controller)/control.tsx` | live video, D-pad, STOP, REC, Auto mode, detection panel |
| Settings | `app/(controller)/settings.tsx` | |
| Help | `app/(controller)/help.tsx` | |

## Code map

| Path | Job |
|---|---|
| `context/ConnectionContext.tsx` | the WebSocket connection, reconnecting, latency pings, and robot telemetry, detections and findings history from the Pi |
| `constants/socket.ts` | message types shared with the Pi server's protocol |
| `constants/robotProfiles.ts` | robot profiles: Raspberry Pi (default) and the legacy direct ESP32 |
| `components/robot-control/VideoFeed.tsx` | MJPEG player (a WebView on phones, `<img>` on web) that reconnects on its own |
| `components/robot-control/DetectionPanel.tsx` | live pest / disease results over the video |
| `components/robot-control/DetailPanel.tsx` | Pi telemetry and findings from this session |
| `components/DirectionalPad.tsx` | D-pad. `control.tsx` turns presses into `{speed, turn, hold}`, sent every 100 ms while held |

## Scripts

| Command | |
|---|---|
| `npm run lint` / `npm run format` | ESLint + Prettier |
| `npm run pi:dev` | starts the Pi server here with a test-pattern camera and simulated motors |
| `npm run test:pi -- <pi-ip>` | drives forward, turns and stops, then prints telemetry, latency and video fps |
| `scripts/legacy-ws-tests/` | older test scripts for the direct-ESP32 motor board |

## Builds

`eas build` uses `eas.json`. In `app.json`, `expo-build-properties` turns on cleartext traffic so Android release builds can reach `ws://` and `http://` addresses on the local network. If npm reports a version mismatch for it, run `npx expo install expo-build-properties`.

Keep the `slug` (`robot-control-app`) and the Android `package` unchanged unless you're creating a new Expo project or store listing: the existing EAS project and installed apps are tied to them.
