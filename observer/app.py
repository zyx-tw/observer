# observer: the live view of the lab camera, with a box and a name on each face.
#
# The Pi sends JPEG frames to the camera port (8090, bearer token, the Pi's
# tailnet address only). Each frame goes to every viewer at once; a separate
# thread takes the newest frame whenever it is free, finds the faces and sends
# the boxes after it. Video never waits for the model.
#
# The web port (8080) is behind the gateway: the page and the stream both need
# a session made through auth.zyx.tw (owner only). Nothing from the camera is
# written to disk: frames live in memory until the next one replaces them.
import asyncio
import json
import os
import re
import struct
import threading
import time

import cv2
import numpy as np
from aiohttp import WSMsgType, web

from observer import otel
from observer.gate import STATE_COOKIE, Gate, GateError
from observer.store import Store

SESSION_COOKIE = "__Host-observer"
WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
NO_STORE = {"cache-control": "no-store", "x-content-type-options": "nosniff", "referrer-policy": "strict-origin"}
LIVE_EVERY_S = 15
MAX_FRAME = 512 * 1024
# A frame: kind 1, sequence, capture time on the Pi, receive time here.
FRAME_HEADER = struct.Struct("<BIdd")
# What the Pi sends: sequence, capture time, then the JPEG.
CAM_HEADER = struct.Struct("<Id")


class Viewer:
    """One browser. It always gets the newest frame; a slow one skips frames
    instead of building a queue."""

    def __init__(self, ws):
        self.ws = ws
        self.frame = None
        self.texts = []
        self.ready = asyncio.Event()

    def push_frame(self, data):
        self.frame = data
        self.ready.set()

    def push_text(self, text):
        self.texts = self.texts[-4:] + [text]
        self.ready.set()

    async def pump(self):
        while not self.ws.closed:
            await self.ready.wait()
            self.ready.clear()
            frame, self.frame = self.frame, None
            texts, self.texts = self.texts, []
            if frame is not None:
                await self.ws.send_bytes(frame)
            for text in texts:
                await self.ws.send_str(text)


class Hub:
    def __init__(self, faces, people_path, threshold, loop, max_fps=8.0):
        self.faces = faces
        # The GPU is shared with zyx-tw/embed (roll's photo vectors): a model
        # running flat out makes those 3.5 times slower, so cap the model's rate.
        # The video itself is not capped.
        self.min_interval = 1.0 / max_fps if max_fps > 0 else 0.0
        self.people_path = people_path
        self.threshold = threshold
        self.loop = loop
        self.viewers = set()
        self.latest = None
        self.wake = threading.Event()
        self.camera_at = 0.0
        self.people = None
        self.people_mtime = None
        self.load_people()

    def load_people(self):
        from observer.vision import People

        try:
            mtime = os.path.getmtime(self.people_path)
        except OSError:
            mtime = None
        if mtime == self.people_mtime and self.people is not None:
            return
        entries = []
        if mtime is not None:
            with open(self.people_path) as file:
                entries = json.load(file)["people"]
        self.people = People(entries, self.threshold)
        self.people_mtime = mtime
        otel.log("people", {"count": len(entries), "vectors": len(self.people.names)})

    def frame(self, seq, captured, jpeg):
        received = time.time()
        self.camera_at = received
        data = FRAME_HEADER.pack(1, seq, captured, received) + jpeg
        for viewer in self.viewers:
            viewer.push_frame(data)
        if self.viewers:
            self.latest = (seq, captured, received, jpeg)
            self.wake.set()

    def send_text(self, text):
        for viewer in self.viewers:
            viewer.push_text(text)

    def run(self):
        """The model thread: newest frame in, boxes out."""
        checked = 0.0
        while True:
            self.wake.wait()
            self.wake.clear()
            item, self.latest = self.latest, None
            if item is None:
                continue
            if time.monotonic() - checked > 5:
                checked = time.monotonic()
                self.load_people()
            seq, captured, received, jpeg = item
            started = time.time()
            bgr = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            found = []
            for face in self.faces.find(bgr):
                name, score = self.people.name(face["vector"])
                found.append({"box": [round(float(v), 1) for v in face["box"]], "name": name, "match": round(score, 3)})
            done = time.time()
            text = json.dumps({"type": "faces", "seq": seq, "captured": captured, "received": received, "started": started, "done": done, "faces": found})
            self.loop.call_soon_threadsafe(self.send_text, text)
            time.sleep(max(0.0, self.min_interval - (time.time() - started)))


REVIEW_NAME = re.compile(r"^[a-z0-9_-]{1,64}\.(html|css|jpg)$")


def review_file(data, name):
    """The path of a file in <data>/review, or None for any other name."""
    if not REVIEW_NAME.match(name):
        return None
    path = os.path.join(data, "review", name)
    return path if os.path.isfile(path) else None


def cookies_of(request):
    return {key: morsel for key, morsel in request.cookies.items()}


def make_web(config, gate, store, hub):
    routes = web.RouteTableDef()

    async def session(request):
        """The auth sid of a signed-in owner whose auth.zyx.tw session stands, else None."""
        found = store.find(request.cookies.get(SESSION_COOKIE))
        if not found:
            return None
        sid, user = found
        if user != "owner":
            return None
        if not await asyncio.to_thread(gate.live, sid):
            return None
        return sid

    @routes.get("/health")
    async def health(request):
        return web.json_response(
            {"ok": True, "device": hub.faces.device, "camera": time.time() - hub.camera_at < 5},
            headers=NO_STORE,
        )

    @routes.get("/")
    async def page(request):
        if not await session(request):
            raise web.HTTPFound("/auth/start", headers=NO_STORE)
        return web.FileResponse(os.path.join(WEB_DIR, "index.html"), headers={**NO_STORE, "content-security-policy": "default-src 'self'; img-src 'self' blob:; style-src 'self'; connect-src 'self'; frame-ancestors 'none'"})

    @routes.get("/view.js")
    async def script(request):
        return web.FileResponse(os.path.join(WEB_DIR, "view.js"), headers=NO_STORE)

    @routes.get("/view.css")
    async def style(request):
        return web.FileResponse(os.path.join(WEB_DIR, "view.css"), headers=NO_STORE)

    @routes.get("/review/{name}")
    async def review(request):
        # Candidates proposed for enrolment, for the owner to check before
        # scripts/enrol.py runs. The folder is written by hand and emptied
        # once the owner has decided.
        if not await session(request):
            raise web.HTTPFound("/auth/start", headers=NO_STORE)
        path = review_file(config["data"], request.match_info["name"])
        if not path:
            raise web.HTTPNotFound(headers=NO_STORE)
        return web.FileResponse(path, headers={**NO_STORE, "content-security-policy": "default-src 'self'; frame-ancestors 'none'"})

    @routes.get("/auth/start")
    async def start(request):
        location, cookie = gate.start()
        response = web.HTTPFound(location, headers=NO_STORE)
        response.headers["set-cookie"] = cookie
        raise response

    @routes.post("/auth/callback")
    async def callback(request):
        if (request.content_length or 0) > 8192:
            return web.Response(status=413, text="size", headers=NO_STORE)
        body = await request.content.read(8193)
        try:
            grant = gate.callback(request.method, {k.lower(): v for k, v in request.headers.items()}, {STATE_COOKIE: request.cookies.get(STATE_COOKIE)}, body)
        except GateError as error:
            otel.log("signin", {"status": error.status, "reason": str(error)}, "WARN")
            return web.Response(status=error.status, text=str(error), headers=NO_STORE)
        if grant["user"]["id"] != "owner":
            otel.log("signin", {"status": 403, "reason": "not owner"}, "WARN")
            return web.Response(status=403, text="owner only", headers=NO_STORE)
        token = store.open(grant["sid"], grant["user"]["id"], grant["expires_at"])
        max_age = max(0, int(grant["expires_at"] - time.time()))
        response = web.HTTPSeeOther("/", headers=NO_STORE)
        response.headers.add("set-cookie", gate.clear_state)
        response.headers.add("set-cookie", f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={max_age}")
        otel.log("signin", {"status": 303})
        raise response

    @routes.post("/auth/signout")
    async def signout(request):
        if request.headers.get("origin") != config["origin"]:
            return web.Response(status=403, text="origin", headers=NO_STORE)
        store.close(request.cookies.get(SESSION_COOKIE))
        response = web.HTTPSeeOther(config["auth_origin"], headers=NO_STORE)
        response.headers["set-cookie"] = f"{SESSION_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"
        raise response

    @routes.get("/ws")
    async def stream(request):
        # A page on another site must not open the stream with our cookie.
        if request.headers.get("origin") != config["origin"]:
            return web.Response(status=403, text="origin", headers=NO_STORE)
        sid = await session(request)
        if not sid:
            return web.Response(status=401, text="sign in", headers=NO_STORE)
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=4096)
        await ws.prepare(request)
        viewer = Viewer(ws)
        hub.viewers.add(viewer)
        otel.log("viewer", {"open": len(hub.viewers)})
        pump = asyncio.create_task(viewer.pump())

        async def recheck():
            # A sign-out or revoke at auth.zyx.tw ends the stream within LIVE_EVERY_S.
            while not ws.closed:
                await asyncio.sleep(LIVE_EVERY_S)
                if not store.find(request.cookies.get(SESSION_COOKIE)) or not await asyncio.to_thread(gate.live, sid):
                    await ws.close(code=4401, message=b"signed out")

        checker = asyncio.create_task(recheck())
        try:
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    # Clock check: the page sends its time, gets ours back.
                    try:
                        ping = json.loads(message.data)
                        if ping.get("type") == "ping":
                            viewer.push_text(json.dumps({"type": "pong", "t": ping.get("t"), "server": time.time()}))
                    except (ValueError, AttributeError):
                        pass
        finally:
            hub.viewers.discard(viewer)
            pump.cancel()
            checker.cancel()
            otel.log("viewer", {"open": len(hub.viewers)})
        return ws

    app = web.Application(client_max_size=8192)
    app.add_routes(routes)
    return app


def make_camera(config, hub):
    expected = f"Bearer {config['camera_token']}"
    routes = web.RouteTableDef()

    @routes.get("/cam")
    async def camera(request):
        import hmac

        if not config["camera_token"] or not hmac.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
            return web.Response(status=401, text="token")
        ws = web.WebSocketResponse(heartbeat=10, max_msg_size=MAX_FRAME)
        await ws.prepare(request)
        otel.log("camera", {"connected": True})
        async for message in ws:
            if message.type == WSMsgType.BINARY and len(message.data) > CAM_HEADER.size:
                seq, captured = CAM_HEADER.unpack_from(message.data)
                hub.frame(seq, captured, message.data[CAM_HEADER.size :])
        otel.log("camera", {"connected": False})
        return ws

    app = web.Application(client_max_size=MAX_FRAME)
    app.add_routes(routes)
    return app


def load_config():
    env = os.environ
    return {
        "origin": env.get("OBSERVER_ORIGIN", "https://observer.zyx.tw"),
        "auth_origin": env.get("OBSERVER_AUTH_ORIGIN", "https://auth.zyx.tw"),
        "auth_key": json.loads(env.get("OBSERVER_AUTH_KEY") or open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth-key.json")).read()),
        "camera_token": env.get("OBSERVER_CAMERA_TOKEN", ""),
        "data": env.get("OBSERVER_DATA", "/var/lib/observer"),
        "threshold": float(env.get("OBSERVER_THRESHOLD", "0.45")),
        "device": env.get("OBSERVER_DEVICE", "GPU"),
        "max_fps": float(env.get("OBSERVER_MAX_FPS", "8")),
        "web_port": int(env.get("OBSERVER_WEB_PORT", "8080")),
        "camera_port": int(env.get("OBSERVER_CAMERA_PORT", "8090")),
    }


async def serve(config):
    from observer.vision import Faces

    if not config["camera_token"]:
        raise SystemExit("OBSERVER_CAMERA_TOKEN is required")
    store = Store(os.path.join(config["data"], "observer.db"))
    gate = Gate(config["auth_origin"], "observer", config["origin"], config["auth_key"], store.spend)
    faces = Faces(os.path.join(config["data"], "models"), config["device"])
    hub = Hub(faces, os.path.join(config["data"], "people.json"), config["threshold"], asyncio.get_running_loop(), config["max_fps"])
    threading.Thread(target=hub.run, daemon=True).start()
    runners = []
    for app, port in ((make_web(config, gate, store, hub), config["web_port"]), (make_camera(config, hub), config["camera_port"])):
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", port).start()
        runners.append(runner)
    otel.log("ready", {"device": faces.device, "web": config["web_port"], "camera": config["camera_port"]})
    await asyncio.Event().wait()


def main():
    asyncio.run(serve(load_config()))


if __name__ == "__main__":
    main()
