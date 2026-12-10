# SCRFD detector + ArcFace recogniser on onnxruntime or OpenVINO, at any input size.
# Same decoding as zyx-tw/embed embed/faces.py, with the input size as a parameter.
import numpy as np
import cv2

ARCFACE_POINTS = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
    dtype=np.float32,
)


def nms(boxes, scores, thresh=0.4):
    x1, y1, x2, y2 = boxes.T
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = scores.argsort()[::-1]
    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(i)
        w = np.maximum(0.0, np.minimum(x2[i], x2[order[1:]]) - np.maximum(x1[i], x1[order[1:]]) + 1)
        h = np.maximum(0.0, np.minimum(y2[i], y2[order[1:]]) - np.maximum(y1[i], y1[order[1:]]) + 1)
        overlap = w * h / (areas[i] + areas[order[1:]] - w * h)
        order = order[np.where(overlap <= thresh)[0] + 1]
    return keep


def similarity(source, target):
    mean_s, mean_t = source.mean(0), target.mean(0)
    s, t = source - mean_s, target - mean_t
    u, d, vt = np.linalg.svd(t.T @ s / len(source))
    sign = np.eye(2)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sign[1, 1] = -1
    rotation = u @ sign @ vt
    scale = np.trace(np.diag(d) @ sign) / s.var(0).sum()
    shift = mean_t - scale * rotation @ mean_s
    return np.hstack([scale * rotation, shift[:, None]]).astype(np.float32)


class Runner:
    """One ONNX model on 'ort' or 'ov-cpu' / 'ov-gpu'."""

    def __init__(self, path, engine, threads, shape=None):
        self.engine = engine
        if engine == "ort":
            import onnxruntime as ort
            o = ort.SessionOptions()
            o.intra_op_num_threads = threads
            o.inter_op_num_threads = 1
            o.log_severity_level = 3
            self.s = ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])
            self.name = self.s.get_inputs()[0].name
        else:
            import openvino as ov
            core = ov.Core()
            model = core.read_model(path)
            if shape:
                model.reshape({model.inputs[0]: shape})
            device = "GPU" if engine == "ov-gpu" else "CPU"
            cfg = {"PERFORMANCE_HINT": "LATENCY"}
            if device == "CPU":
                cfg["INFERENCE_NUM_THREADS"] = threads
            self.c = core.compile_model(model, device, cfg)
            self.req = self.c.create_infer_request()

    def __call__(self, blob):
        if self.engine == "ort":
            return self.s.run(None, {self.name: blob})
        self.req.infer({0: blob})
        return [self.req.get_output_tensor(i).data.copy() for i in range(len(self.c.outputs))]


class Detector:
    def __init__(self, path, engine, threads, width=640, height=480, threshold=0.5):
        # Every stride must divide the input, so round up to a multiple of 32.
        self.w, self.h, self.threshold = -(-width // 32) * 32, -(-height // 32) * 32, threshold
        width, height = self.w, self.h
        self.r = Runner(path, engine, threads, [1, 3, height, width])
        self.anchors = {}

    def centers(self, stride):
        if stride not in self.anchors:
            gh, gw = self.h // stride, self.w // stride
            grid = np.stack(np.mgrid[:gh, :gw][::-1], axis=-1).astype(np.float32)
            grid = (grid * stride).reshape(-1, 2)
            self.anchors[stride] = np.stack([grid] * 2, axis=1).reshape(-1, 2)
        return self.anchors[stride]

    def __call__(self, bgr):
        ih, iw = bgr.shape[:2]
        scale = min(self.w / iw, self.h / ih)
        nw, nh = int(iw * scale), int(ih * scale)
        canvas = np.zeros((self.h, self.w, 3), dtype=np.uint8)
        canvas[:nh, :nw] = bgr if (nw, nh) == (iw, ih) else cv2.resize(bgr, (nw, nh))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128, (self.w, self.h), (127.5, 127.5, 127.5), swapRB=True)
        out = self.r(blob)
        # Sort the 9 outputs: scores (1 col), boxes (4), points (10), each by stride (rows).
        by = {1: [], 4: [], 10: []}
        for o in out:
            o = o.reshape(-1, o.shape[-1])
            by[o.shape[1]].append(o)
        for outs in by.values():
            outs.sort(key=lambda a: -a.shape[0])
        S, B, P = [], [], []
        for level, stride in enumerate((8, 16, 32)):
            scores = by[1][level].reshape(-1)
            dist = by[4][level] * stride
            off = by[10][level] * stride
            keep = np.where(scores >= self.threshold)[0]
            c = self.centers(stride)
            boxes = np.stack([c[:, 0] - dist[:, 0], c[:, 1] - dist[:, 1], c[:, 0] + dist[:, 2], c[:, 1] + dist[:, 3]], -1)
            pts = np.stack([c[:, i % 2] + off[:, i] for i in range(10)], -1).reshape(-1, 5, 2)
            S.append(scores[keep]); B.append(boxes[keep]); P.append(pts[keep])
        S, B, P = np.concatenate(S), np.concatenate(B) / scale, np.concatenate(P) / scale
        k = nms(B, S)
        return B[k], P[k], S[k]


class Recogniser:
    def __init__(self, path, engine, threads):
        self.r = Runner(path, engine, threads, [1, 3, 112, 112])

    def __call__(self, bgr, points):
        crop = cv2.warpAffine(bgr, similarity(points.astype(np.float32), ARCFACE_POINTS), (112, 112), borderValue=0.0)
        blob = cv2.dnn.blobFromImage(crop, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        v = self.r(blob)[0].reshape(-1)
        return v / np.linalg.norm(v)
