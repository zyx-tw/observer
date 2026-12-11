<!-- 翻译自 README.md(2026-12-11 版)。只翻 "For AI agents" 以上的章节，英文版更新时一起改。 -->

<div align="center">

<h1>observer</h1>

<p><strong>实验室摄影机的实时画面，在每张脸上标出框与名字。</strong></p>

[![License](https://img.shields.io/github/license/zyx-tw/observer?style=flat-square)](LICENSE)

[English](README.md) | [繁體中文](README.zh-TW.md) | **简体中文**

</div>

一台 Raspberry Pi 把 USB 摄影机的画面送到 enderchest 上的小型服务器。服务器用 Intel GPU 找脸，并认出已登录的人。页面一收到画面就显示，框叠在上面。不录任何东西。

## 功能

- **实时观看**：每张画面立刻送到页面，模型不会拖慢图像。
- **认出已登录的人**：已登录的人显示名字，其他人显示「unknown」。
- **从 gallery 登录**：gallery.winlab.tw 上标好的人脸会变成矢量，不拷贝照片。
- **登录一次**：页面与串流都需要 auth.zyx.tw 的 session，只限拥有者。
- **看延迟**：`?stats` 把时间拆成摄影机到服务器、服务器到页面，以及绘制。

## 快速开始

```sh
sh deploy/install.sh
curl -s http://localhost:8080/health
```

## 使用方式

1. 在 CT 上以 root 运行 `sh deploy/install.sh`：它会建好 Python 环境。
2. 安装 app 为 `observer` 的 land agent，依 `deploy/env.example` 写 `/srv/apps/observer/env`，再把 `deploy/hardening.conf` 拷贝到 `/etc/systemd/system/carrel-app-observer.service.d/`。
3. 在 Pi 上把 `pi/cam.py` 拷贝到 `/opt/observer-cam/`，用同一个摄影机 token 写 `/etc/observer-cam.env`，再激活 `pi/observer-cam.service`。
4. 登录一个人：用 `scripts/gallery-faces.sql` 导出他的脸，再运行 `python3 scripts/enrol.py --name <name> --id <keycloak id> --faces export.json --people /var/lib/observer/people.json`。只登录目前的实验室成员(portal 的成员名单)，且至少要有 5 张一致的脸。
5. 立刻移除一个人：`python3 scripts/forget.py --people /var/lib/observer/people.json <name or keycloak id>`。
6. 打开 https://observer.zyx.tw。

## 设置

| 参数 | 作用 | 预设 |
|------|------|------|
| `OBSERVER_CAMERA_TOKEN` | Pi 送出的 bearer token | 必填 |
| `OBSERVER_ORIGIN` | 页面的 origin，用于登录与串流的 Origin 检查 | `https://observer.zyx.tw` |
| `OBSERVER_THRESHOLD` | 脸要达到多少 cosine 才标名字 | `0.45` |
| `OBSERVER_MAX_FPS` | 有人在看时模型多常跑一次。图像本身不限速 | `8` |
| `OBSERVER_DEVICE` | 模型用 `GPU` 或 `CPU` | `GPU` |
| `OBSERVER_DATA` | session、模型与 `people.json` | `/var/lib/observer` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP JSON log 的去处 | 关 |

## 运作方式

```mermaid
flowchart LR
  C[USB camera] --> P[Pi: JPEG] -- tailnet :8090 --> S[observer CT 2213]
  S -- frame at once --> B[page]
  S --> M[SCRFD 2.5G + ArcFace r50, Intel GPU] -- boxes and names --> B
  G[gateway + auth.zyx.tw] --> B
```

1. Pi 读 640 x 480 的画面，每张编成 JPEG，经 tailnet 送出。
2. 服务器把画面传给每个开着的页面，再把最新一张交给模型线程。
3. 模型在 N150 的 GPU 上找脸(23 ms)，再把每张脸转成矢量(每张 28 ms)。
4. 页面画出画面，若最新的框属于半秒内的画面，就一起画上去。

模型是在实际硬件上量测后选的(`bench/`，10 张摄影机画面，各 3 次)：

| 模型 | 位置 | p50 |
|------|------|-----|
| SCRFD 10G, 640 x 480 | N150 GPU | 55 ms |
| SCRFD 2.5G, 640 x 480 | N150 GPU | 23 ms |
| SCRFD 2.5G, 640 x 480 | Pi 4, 4 threads | 628 ms |
| SCRFD 500M, 320 x 240 | Pi 4, 4 threads | 65 ms |
| ArcFace w600k_r50 | N150 GPU | 28 ms |
| ArcFace w600k_r50 | N150 CPU, OpenVINO, 4 threads | 137 ms |

GPU 与 zyx-tw/embed 共用。模型全速跑(15.7 fps)时，roll 一张照片的矢量要 19.1 秒，不是 5.4 秒。限 8 fps 时要 10.5 秒，限 4 fps 时要 7.3 秒(各 3 张照片)。只有在页面开着时模型才会跑。

InsightFace 权重只限非商业研究使用。

## 其他

给 AI agent 的结构化信息与开发说明在[英文版](README.md#for-ai-agents)。

## 授权

[MIT](LICENSE)。InsightFace 模型权重维持自己的非商业授权。
