<!-- 翻譯自 README.md(2026-12-11 版)。只翻 "For AI agents" 以上的章節，英文版更新時一起改。 -->

<div align="center">

<h1>observer</h1>

<p><strong>實驗室攝影機的即時畫面，在每張臉上標出框與名字。</strong></p>

[![License](https://img.shields.io/github/license/zyx-tw/observer?style=flat-square)](LICENSE)

[English](README.md) | **繁體中文** | [简体中文](README.zh-CN.md)

</div>

一台 Raspberry Pi 把 USB 攝影機的畫面送到 enderchest 上的小型伺服器。伺服器用 Intel GPU 找臉，並認出已登錄的人。頁面一收到畫面就顯示，框疊在上面。不錄任何東西。

## 功能

- **即時觀看**：每張畫面立刻送到頁面，模型不會拖慢影像。
- **認出已登錄的人**：已登錄的人顯示名字，其他人顯示「unknown」。
- **從 gallery 登錄**：gallery.winlab.tw 上標好的人臉會變成向量，不複製照片。
- **登入一次**：頁面與串流都需要 auth.zyx.tw 的 session，只限擁有者。
- **看延遲**：`?stats` 把時間拆成攝影機到伺服器、伺服器到頁面，以及繪製。

## 快速開始

```sh
sh deploy/install.sh
curl -s http://localhost:8080/health
```

## 使用方式

1. 在 CT 上以 root 執行 `sh deploy/install.sh`：它會建好 Python 環境。
2. 安裝 app 為 `observer` 的 land agent，依 `deploy/env.example` 寫 `/srv/apps/observer/env`，再把 `deploy/hardening.conf` 複製到 `/etc/systemd/system/carrel-app-observer.service.d/`。
3. 在 Pi 上把 `pi/cam.py` 複製到 `/opt/observer-cam/`，用同一個攝影機 token 寫 `/etc/observer-cam.env`，再啟用 `pi/observer-cam.service`。
4. 登錄一個人：用 `scripts/gallery-faces.sql` 匯出他的臉，再執行 `python3 scripts/enrol.py --name <name> --id <keycloak id> --faces export.json --people /var/lib/observer/people.json`。只登錄目前的實驗室成員(portal 的成員名單)，且至少要有 5 張一致的臉。
5. 立刻移除一個人：`python3 scripts/forget.py --people /var/lib/observer/people.json <name or keycloak id>`。
6. 打開 https://observer.zyx.tw。

## 設定

| 參數 | 作用 | 預設 |
|------|------|------|
| `OBSERVER_CAMERA_TOKEN` | Pi 送出的 bearer token | 必填 |
| `OBSERVER_ORIGIN` | 頁面的 origin，用於登入與串流的 Origin 檢查 | `https://observer.zyx.tw` |
| `OBSERVER_THRESHOLD` | 臉要達到多少 cosine 才標名字 | `0.45` |
| `OBSERVER_MAX_FPS` | 有人在看時模型多常跑一次。影像本身不限速 | `8` |
| `OBSERVER_DEVICE` | 模型用 `GPU` 或 `CPU` | `GPU` |
| `OBSERVER_DATA` | session、模型與 `people.json` | `/var/lib/observer` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP JSON log 的去處 | 關 |

## 運作方式

```mermaid
flowchart LR
  C[USB camera] --> P[Pi: JPEG] -- tailnet :8090 --> S[observer CT 2213]
  S -- frame at once --> B[page]
  S --> M[SCRFD 2.5G + ArcFace r50, Intel GPU] -- boxes and names --> B
  G[gateway + auth.zyx.tw] --> B
```

1. Pi 讀 640 x 480 的畫面，每張編成 JPEG，經 tailnet 送出。
2. 伺服器把畫面傳給每個開著的頁面，再把最新一張交給模型執行緒。
3. 模型在 N150 的 GPU 上找臉(23 ms)，再把每張臉轉成向量(每張 28 ms)。
4. 頁面畫出畫面，若最新的框屬於半秒內的畫面，就一起畫上去。

模型是在實際硬體上量測後選的(`bench/`，10 張攝影機畫面，各 3 次)：

| 模型 | 位置 | p50 |
|------|------|-----|
| SCRFD 10G, 640 x 480 | N150 GPU | 55 ms |
| SCRFD 2.5G, 640 x 480 | N150 GPU | 23 ms |
| SCRFD 2.5G, 640 x 480 | Pi 4, 4 threads | 628 ms |
| SCRFD 500M, 320 x 240 | Pi 4, 4 threads | 65 ms |
| ArcFace w600k_r50 | N150 GPU | 28 ms |
| ArcFace w600k_r50 | N150 CPU, OpenVINO, 4 threads | 137 ms |

GPU 與 zyx-tw/embed 共用。模型全速跑(15.7 fps)時，roll 一張照片的向量要 19.1 秒，不是 5.4 秒。限 8 fps 時要 10.5 秒，限 4 fps 時要 7.3 秒(各 3 張照片)。只有在頁面開著時模型才會跑。

InsightFace 權重只限非商業研究使用。

## 其他

給 AI agent 的結構化資訊與開發說明在[英文版](README.md#for-ai-agents)。

## 授權

[MIT](LICENSE)。InsightFace 模型權重維持自己的非商業授權。
