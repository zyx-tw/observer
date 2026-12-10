# observer-cam: runs on the Pi. Reads the USB camera (YUYV, 640 x 480), turns
# each frame into a JPEG and sends it to the observer server over a WebSocket.
# The Pi opens no port: it connects out, and reconnects when the link drops.
# Frames are never written to disk.
#
# Each message: sequence (u32), capture time (f64, seconds since the epoch,
# this clock is NTP-synced), then the JPEG.
import os
import struct
import sys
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
    # One buffer: a frame waiting in the driver is a frame shown late.
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        raise OSError(f"cannot open {DEVICE}")
    return cap


def run():
    cap = open_camera()
    seq = 0
    with connect(URL, additional_headers={"Authorization": f"Bearer {TOKEN}"}, max_size=None, open_timeout=10, compression=None) as ws:
        print("connected", URL, flush=True)
        while True:
            ok, frame = cap.read()
            captured = time.time()
            if not ok:
                raise OSError("camera read failed")
            ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, QUALITY])
            seq = (seq + 1) & 0xFFFFFFFF
            ws.send(HEADER.pack(seq, captured) + jpeg.tobytes())


def main():
    while True:
        try:
            run()
        except KeyboardInterrupt:
            sys.exit(0)
        except Exception as error:  # noqa: BLE001 - log, wait, try again
            print("observer-cam:", type(error).__name__, error, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    main()
