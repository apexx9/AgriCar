// End-to-end check of the Raspberry Pi server, run from mobile/.
// Usage: node scripts/test-pi-server.js 192.168.1.50   (or npm run test:pi -- <ip>)
// Drives gently forward, turns, stops, and prints telemetry, detections and
// round-trip latency. Keep the wheels off the ground the first time.
const WebSocket = require("ws")
const http = require("http")

const host = process.argv[2] || "172.20.10.3"
const port = process.argv[3] || 5000
const wsUrl = `ws://${host}:${port}/ws`

console.log(`Connecting to ${wsUrl} ...`)
const ws = new WebSocket(wsUrl)
const send = (m) => ws.readyState === 1 && ws.send(JSON.stringify(m))
let repeat = null
const hold = (speed, turn) => {
  clearInterval(repeat)
  repeat = setInterval(() => send({ speed, turn, hold: true }), 100) // same as the app
}

ws.on("open", () => {
  console.log("✅ connected")
  setInterval(() => send({ type: "ping", t: Date.now() }), 1000)
  setTimeout(() => { console.log("➡️  forward"); hold(0.4, 0) }, 1000)
  setTimeout(() => { console.log("↪️  turn right"); hold(0, 0.5) }, 2500)
  setTimeout(() => { console.log("🛑 stop"); clearInterval(repeat); send({ speed: 0, turn: 0, hold: false }); send({ type: "stop" }) }, 4000)
  setTimeout(() => checkVideo(), 4500)
})

ws.on("message", (raw) => {
  const m = JSON.parse(raw)
  if (m.type === "pong") console.log(`⏱  round trip ${Date.now() - m.t} ms`)
  else if (m.type === "telemetry") console.log("📊", JSON.stringify(m.data))
  else if (m.type === "detections") {
    if (m.data.items.length) console.log("🐛", m.data.items.map((d) => `${d.category}:${d.label} ${(d.score * 100) | 0}%`).join(", "))
  } else console.log("📥", m)
})

ws.on("error", (e) => console.log("❌", e.message))

function checkVideo() {
  const url = `http://${host}:${port}/stream.mjpg`
  const t0 = Date.now()
  let bytes = 0, frames = 0
  console.log(`🎥 reading ${url} for 3 s ...`)
  const req = http.get(url, (res) => {
    res.on("data", (chunk) => {
      bytes += chunk.length
      frames += chunk.toString("latin1").split("\xff\xd9").length - 1
    })
  })
  req.on("error", (e) => console.log("❌ video:", e.message))
  setTimeout(() => {
    req.destroy()
    const s = (Date.now() - t0) / 1000
    console.log(`🎥 ${frames} frames, ${(bytes / 1024 / s).toFixed(0)} KB/s, ~${(frames / s).toFixed(1)} fps`)
    ws.close()
    process.exit(0)
  }, 3000)
}
