# Time detection and recognition on saved frames: 3 runs x every frame, p50/p95 in ms.
import glob
import json
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from scrfd import Detector, Recogniser

frames = [cv2.imread(p) for p in sorted(glob.glob(sys.argv[1] + "/*.jpg"))]
dets = json.loads(sys.argv[2])  # [[label, path, w, h], ...]
recs = json.loads(sys.argv[3])  # [[label, path], ...]
engines = sys.argv[4].split(",")
threads = [int(t) for t in sys.argv[5].split(",")]


def stats(xs):
    xs = np.array(xs) * 1000
    return f"p50 {np.percentile(xs,50):6.1f}  p95 {np.percentile(xs,95):6.1f}"


for engine in engines:
    for t in threads:
        if engine == "ov-gpu" and t != threads[0]:
            continue
        for label, path, w, h in dets:
            d = Detector(path, engine, t, w, h)
            for f in frames[:2]:
                d(f)
            runs = []
            for run in range(3):
                for f in frames:
                    s = time.perf_counter(); b, p, sc = d(f); runs.append(time.perf_counter() - s)
            print(f"det {label:10s} {w}x{h} {engine:6s} t{t}  {stats(runs)}  faces={len(b)}", flush=True)
        for label, path in recs:
            d = Detector(dets[0][1], "ort", 4, 640, 480)
            found = [(f, d(f)) for f in frames]
            found = [(f, p[0]) for f, (b, p, sc) in found if len(b)]
            r = Recogniser(path, engine, t)
            r(*found[0])
            runs = []
            for run in range(3):
                for f, p in found:
                    s = time.perf_counter(); r(f, p); runs.append(time.perf_counter() - s)
            print(f"rec {label:10s} {engine:6s} t{t}  {stats(runs)}  n={len(found)}", flush=True)
