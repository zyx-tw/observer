<div align="center">

<h1>observer</h1>

<p><strong>A live view of the lab camera that puts a box and a name on each face.</strong></p>

[![License](https://img.shields.io/github/license/zyx-tw/observer?style=flat-square)](LICENSE)

**English** | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md)

</div>

A Raspberry Pi sends the USB camera's frames to a small server on enderchest. The server finds faces on the Intel GPU and names the ones it knows. The page shows each frame as soon as it arrives, with the boxes on top. Nothing is recorded.

## Features

- **Watch live**: each frame goes to the page at once; the model never holds the video back.
- **Name known faces**: enrolled people get their name, everyone else shows as "unknown".
- **Enrol from gallery**: a person's labelled faces on gallery.winlab.tw become their vectors, with no photo copied.
- **Sign in once**: the page and the stream need an auth.zyx.tw session, owner only.
- **See the latency**: `?stats` splits the time into camera to server, server to page and drawing.

## Quick start

```sh
sh deploy/install.sh
curl -s http://localhost:8080/health
```

## Usage

1. Run `sh deploy/install.sh` as root on the CT: it builds the Python environment.
2. Install the land agent with app `observer`, write `/srv/apps/observer/env` from `deploy/env.example`, and copy `deploy/hardening.conf` into `/etc/systemd/system/carrel-app-observer.service.d/`.
3. On the Pi, copy `pi/cam.py` to `/opt/observer-cam/`, write `/etc/observer-cam.env` with the same camera token, and enable `pi/observer-cam.service`.
4. Enrol a person: export their faces with `scripts/gallery-faces.sql`, then run `python3 scripts/enrol.py --name <name> --id <keycloak id> --faces export.json --people /var/lib/observer/people.json`. Enrol only current lab members (portal's member list), with at least 5 faces that agree.
5. Remove a person at once: `python3 scripts/forget.py --people /var/lib/observer/people.json <name or keycloak id>`.
6. Open https://observer.zyx.tw.

## Configuration

| Key | Sets | Default |
|-----|------|---------|
| `OBSERVER_CAMERA_TOKEN` | the bearer token the Pi sends | required |
| `OBSERVER_ORIGIN` | the page's origin, for sign-in and the stream's Origin check | `https://observer.zyx.tw` |
| `OBSERVER_THRESHOLD` | the cosine a face must reach to get a name | `0.45` |
| `OBSERVER_MAX_FPS` | how often the model runs while someone watches; the video is not capped | `8` |
| `OBSERVER_DEVICE` | `GPU` or `CPU` for the models | `GPU` |
| `OBSERVER_DATA` | sessions, models and `people.json` | `/var/lib/observer` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | where OTLP/HTTP JSON logs go | off |

## How it works

```mermaid
flowchart LR
  C[USB camera] --> P[Pi: JPEG] -- tailnet :8090 --> S[observer CT 2213]
  S -- frame at once --> B[page]
  S --> M[SCRFD 2.5G + ArcFace r50, Intel GPU] -- boxes and names --> B
  G[gateway + auth.zyx.tw] --> B
```

1. The Pi reads 640 x 480 frames, encodes each as JPEG and sends it over the tailnet.
2. The server passes the frame to every open page, then hands the newest frame to the model thread.
3. The model finds faces (23 ms) and turns each into a vector (28 ms per face) on the N150's GPU.
4. The page draws the frame, and the newest boxes when they belong to a frame less than half a second old.

The models were chosen by measurement on the real hardware (`bench/`, 3 runs over 10 camera frames):

| Model | Where | p50 |
|-------|-------|-----|
| SCRFD 10G, 640 x 480 | N150 GPU | 55 ms |
| SCRFD 2.5G, 640 x 480 | N150 GPU | 23 ms |
| SCRFD 2.5G, 640 x 480 | Pi 4, 4 threads | 628 ms |
| SCRFD 500M, 320 x 240 | Pi 4, 4 threads | 65 ms |
| ArcFace w600k_r50 | N150 GPU | 28 ms |
| ArcFace w600k_r50 | N150 CPU, OpenVINO, 4 threads | 137 ms |

The GPU is shared with zyx-tw/embed. With the model running flat out (15.7 fps), a roll photo vector takes 19.1 s instead of 5.4 s; capped at 8 fps it takes 10.5 s, at 4 fps 7.3 s (3 photos each). The model runs only while a page is open.

The InsightFace weights are for non-commercial research use only.

## For AI agents

Facts for coding agents and LLM tools. The rules for changing the code are in [AGENTS.md](AGENTS.md).

- **Summary**: Python server that receives camera frames from a Raspberry Pi, streams them to a signed-in page and names enrolled faces on an Intel GPU.
- **Type**: service
- **Interfaces**: HTTP `https://observer.zyx.tw` (page and viewer stream), camera port 8090 (frames from the Pi, bearer token), `GET /health`
- **Install**: `sh deploy/install.sh` as root on the host
- **Run**: land starts it from `deploy/` after a merge to `main`
- **Verify**: `python3 -m unittest discover -s tests -t .`
- **Config**: `OBSERVER_CAMERA_TOKEN`, `OBSERVER_ORIGIN`, `OBSERVER_THRESHOLD`, `OBSERVER_MAX_FPS`, `OBSERVER_DEVICE`, `OBSERVER_DATA`, `OTEL_EXPORTER_OTLP_ENDPOINT`
- **Secrets**: the camera token, in the env file of the server and of the Pi. Sessions and face vectors stay in `OBSERVER_DATA`.
- **Limits**: one camera and one owner. Nothing from the camera goes to disk. The InsightFace weights are for non-commercial research only.

## Development

```sh
git clone https://github.com/zyx-tw/observer && cd observer
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -t .
```

CI runs ruff and the unit tests. A merge to main deploys through land.

## License

[MIT](LICENSE). The InsightFace model weights keep their own non-commercial license.
