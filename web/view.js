// The live view: draws each frame the moment it arrives, then the newest
// faces on top. ?stats shows where the time goes; ?clock shows the server's
// clock in large digits, to hold in front of the camera for a latency check.
"use strict"
const params = new URLSearchParams(location.search)
const canvas = document.getElementById("view")
const ctx = canvas.getContext("2d")
const state = document.getElementById("state")
const statsBox = document.getElementById("stats")
const clockBox = document.getElementById("clock")
const HEADER = 21 // kind u8, seq u32, captured f64, received f64

// Server time minus page time, from the ping with the shortest round trip.
let offset = 0
let bestRtt = Infinity
const now = () => (performance.timeOrigin + performance.now()) / 1000
const serverNow = () => now() + offset

let faces = null
const samples = { piToServer: [], serverToPage: [], draw: [], glassless: [], model: [], boxLag: [] }
window.observerFrames = [] // seq, captured, shown (server clock), kept for ?stats only
function note(name, value) {
  const list = samples[name]
  list.push(value)
  if (list.length > 300) list.shift()
}
function pct(list, p) {
  if (!list.length) return NaN
  const s = [...list].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]
}
window.observerStats = () => Object.fromEntries(Object.entries(samples).map(([k, v]) => [k, { n: v.length, p50: pct(v, 50) * 1000, p95: pct(v, 95) * 1000 }]))

function drawFaces(frameCaptured) {
  // Boxes older than half a second would point at where a face was, not is.
  if (!faces || Math.abs(frameCaptured - faces.captured) > 0.5) return
  ctx.lineWidth = 3
  ctx.font = "bold 20px ui-monospace, Menlo, monospace"
  ctx.textBaseline = "bottom"
  for (const face of faces.faces) {
    const [x1, y1, x2, y2] = face.box
    const known = face.name !== null
    const color = known ? "#4ade80" : "#fbbf24"
    ctx.strokeStyle = color
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
    const label = known ? face.name : "unknown"
    const width = ctx.measureText(label).width + 10
    ctx.fillStyle = color
    ctx.fillRect(x1 - 1.5, y1 - 26, width, 26)
    ctx.fillStyle = "#000"
    ctx.fillText(label, x1 + 4, y1 - 3)
  }
}

let drawing = false
let pending = null
async function show(buffer, arrived) {
  if (drawing) {
    pending = [buffer, arrived] // keep only the newest
    return
  }
  drawing = true
  const view = new DataView(buffer)
  const seq = view.getUint32(1, true)
  const captured = view.getFloat64(5, true)
  const received = view.getFloat64(13, true)
  const bitmap = await createImageBitmap(new Blob([new Uint8Array(buffer, HEADER)], { type: "image/jpeg" }))
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  drawFaces(captured)
  const shown = serverNow()
  note("piToServer", received - captured)
  note("serverToPage", arrived + offset - received)
  note("draw", shown - (arrived + offset))
  note("glassless", shown - captured)
  if (params.has("stats")) {
    window.observerFrames.push({ seq, captured, shown })
    if (window.observerFrames.length > 600) window.observerFrames.shift()
  }
  drawing = false
  if (pending) {
    const [b, a] = pending
    pending = null
    show(b, a)
  }
}

function connect() {
  const ws = new WebSocket(`wss://${location.host}/ws`)
  ws.binaryType = "arraybuffer"
  let pinger
  ws.onopen = () => {
    state.textContent = "Live"
    const ping = () => ws.send(JSON.stringify({ type: "ping", t: now() }))
    ping()
    pinger = setInterval(ping, 2000)
  }
  ws.onmessage = (event) => {
    const arrived = now()
    if (typeof event.data !== "string") return void show(event.data, arrived)
    const message = JSON.parse(event.data)
    if (message.type === "pong") {
      const rtt = arrived - message.t
      if (rtt < bestRtt) {
        bestRtt = rtt
        offset = message.server + rtt / 2 - arrived
      }
    } else if (message.type === "faces") {
      faces = message
      note("model", message.done - message.started)
      note("boxLag", arrived + offset - message.received)
    }
  }
  ws.onclose = (event) => {
    clearInterval(pinger)
    if (event.code === 4401) return void location.reload()
    state.textContent = "Reconnecting"
    setTimeout(connect, 1000)
  }
}

if (params.has("clock")) {
  clockBox.hidden = false
  const tick = () => {
    const t = serverNow()
    const s = new Date(t * 1000)
    clockBox.textContent = `${String(s.getSeconds()).padStart(2, "0")}.${String(Math.floor((t % 1) * 1000)).padStart(3, "0")}`
    requestAnimationFrame(tick)
  }
  tick()
}
if (params.has("stats")) {
  statsBox.hidden = false
  setInterval(() => {
    const s = window.observerStats()
    statsBox.textContent = Object.entries(s).map(([k, v]) => `${k.padEnd(13)} p50 ${v.p50.toFixed(0).padStart(4)} p95 ${v.p95.toFixed(0).padStart(4)} ms`).join("\n") + `\nclock rtt ${(bestRtt * 1000).toFixed(0)} ms`
  }, 1000)
}
connect()
