# observer-cam: runs on the Pi. Reads the USB camera (YUYV, 640 x 480), turns
# each frame into a JPEG and sends it to the observer server over a WebSocket.
# The Pi opens no port: it connects out, and reconnects when the link drops.
# Frames are never written to disk.
#
# Each message: sequence (u32), capture time (f64, seconds since the epoch,
# this clock is NTP-synced), then the JPEG.
import os
import struct
import subprocess
import sys
import threading
import time

import cv2
from websockets.sync.client import connect

URL = os.environ.get("OBSERVER_URL", "ws://10.10.12.213:8090/cam")
TOKEN = os.environ["OBSERVER_CAMERA_TOKEN"]
# The by-id path survives a replug; /dev/videoN does not.
DEVICE = os.environ.get("OBSERVER_DEVICE", "/dev/v4l/by-id/usb-ARKMICRO_USB2.0_PC_CAMERA-video-index0")
QUALITY = int(os.environ.get("OBSERVER_JPEG_QUALITY", "80"))
FPS = int(os.environ.get("OBSERVER_FPS", "30"))
HEADER = struct.Struct("<Id")


def open_camera():
    cap = cv2.VideoCapture(DEVICE, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUYV"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, FPS)
    # One driver buffer halves the rate (each read misses the next frame), so
    # keep a few and let the reader thread drain them as they come.
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 4)
    if not cap.isOpened():
        raise OSError(f"cannot open {DEVICE}")
    return cap


class Reader:
    """Reads every frame as the camera delivers it and keeps only the newest,
    so a slow send skips frames instead of showing old ones."""

    def __init__(self, cap):
        self.cap = cap
        self.latest = None
        self.error = None
        self.fresh = threading.Condition()
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            ok, frame = self.cap.read()
            captured = time.time()
            with self.fresh:
                if not ok:
                    self.error = OSError("camera read failed")
                    self.fresh.notify()
                    return
                self.latest = (frame, captured)
                self.fresh.notify()

    def next(self):
        with self.fresh:
            while self.latest is None and self.error is None:
                if not self.fresh.wait(timeout=5):
                    raise OSError("no frame for 5 s")
            if self.error:
                raise self.error
            item, self.latest = self.latest, None
            return item


def run(reader):
    seq = 0
    with connect(URL, additional_headers={"Authorization": f"Bearer {TOKEN}"}, max_size=None, open_timeout=10, compression=None) as ws:
        print("connected", URL, flush=True)
        while True:
            frame, captured = reader.next()
            ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
            seq = (seq + 1) & 0xFFFFFFFF
            ws.send(HEADER.pack(seq, captured) + jpeg.tobytes())


def main():
    # 60 Hz mains in Taiwan; the camera defaults to 50 Hz and flickers.
    subprocess.run(["v4l2-ctl", "-d", DEVICE, "-c", "power_line_frequency=2"], check=False)
    # The camera opens once; a lost link reconnects with the same reader. A
    # camera that stops ends the process, and systemd starts a fresh one.
    reader = Reader(open_camera())
    while True:
        try:
            run(reader)
        except KeyboardInterrupt:
            sys.exit(0)
        except OSError as error:
            if reader.error or "no frame" in str(error):
                print("observer-cam: camera:", error, flush=True)
                sys.exit(1)
            print("observer-cam:", type(error).__name__, error, flush=True)
            time.sleep(2)
        except Exception as error:  # noqa: BLE001 - log, wait, try again
            print("observer-cam:", type(error).__name__, error, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    main()
