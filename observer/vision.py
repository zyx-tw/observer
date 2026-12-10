# Faces in a camera frame: SCRFD finds them, ArcFace turns each into a
# 512-number vector, and the nearest enrolled person names it. The models are
# InsightFace's (non-commercial research use): SCRFD 2.5G from buffalo_m and
# ArcFace w600k_r50 from buffalo_l, the same recogniser zyx-tw/embed and
# gallery.winlab.tw use, so their face vectors compare with ours.
# They run on the Intel GPU through OpenVINO: on the N150 one frame takes about
# 23 ms to detect and 28 ms per face to recognise.
import hashlib
import os
import shutil
import urllib.request
import zipfile

import cv2
import numpy as np

RELEASE = "https://github.com/deepinsight/insightface/releases/download/v0.7/"
# file name -> (pack, sha256)
MODELS = {
    "det_2.5g.onnx": ("buffalo_m", "041f73f47371333d1d17a6fee6c8ab4e6aecabefe398ff32cca4e2d5eaee0af9"),
    "w600k_r50.onnx": ("buffalo_l", "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43"),
}
WIDTH, HEIGHT = 640, 480
DET_THRESHOLD = 0.5
NMS_THRESHOLD = 0.4
# Where ArcFace expects the eyes, nose and mouth corners in its 112 x 112 input.
ARCFACE_POINTS = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
    dtype=np.float32,
)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_models(folder):
    """Both models, downloaded once from their packs and checked."""
    os.makedirs(folder, exist_ok=True)
    paths = {name: os.path.join(folder, name) for name in MODELS}
    for name, (pack, digest) in MODELS.items():
        if os.path.exists(paths[name]):
            continue
        part = os.path.join(folder, pack + ".zip.part")
        with urllib.request.urlopen(RELEASE + pack + ".zip", timeout=60) as response, open(part, "wb") as file:
            shutil.copyfileobj(response, file, 1 << 20)
        with zipfile.ZipFile(part) as zipped:
            member = next(m for m in zipped.namelist() if m.endswith("/" + name) or m == name)
            with zipped.open(member) as source, open(paths[name] + ".part", "wb") as file:
                shutil.copyfileobj(source, file, 1 << 20)
        os.remove(part)
        if sha256(paths[name] + ".part") != digest:
            os.remove(paths[name] + ".part")
            raise RuntimeError(f"{name} does not match its checksum")
        os.replace(paths[name] + ".part", paths[name])
    return paths


def nms(boxes, scores):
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
        order = order[np.where(overlap <= NMS_THRESHOLD)[0] + 1]
    return keep


def similarity(source, target):
    """Rotation, uniform scale and shift taking source points onto target
    (Umeyama), as a 2 x 3 matrix for cv2.warpAffine."""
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


def compile_model(path, shape, device):
    import openvino as ov

    core = ov.Core()
    model = core.read_model(path)
    model.reshape({model.inputs[0]: shape})
    if device == "GPU" and "GPU" not in core.available_devices:
        device = "CPU"
    compiled = core.compile_model(model, device, {"PERFORMANCE_HINT": "LATENCY"})
    return compiled, device


class Faces:
    def __init__(self, folder, device="GPU"):
        paths = fetch_models(folder)
        self.det, self.device = compile_model(paths["det_2.5g.onnx"], [1, 3, HEIGHT, WIDTH], device)
        self.rec, _ = compile_model(paths["w600k_r50.onnx"], [1, 3, 112, 112], device)
        self.det_req = self.det.create_infer_request()
        self.rec_req = self.rec.create_infer_request()
        self.anchors = {stride: self.centers(stride) for stride in (8, 16, 32)}

    @staticmethod
    def centers(stride):
        grid = np.stack(np.mgrid[: HEIGHT // stride, : WIDTH // stride][::-1], axis=-1).astype(np.float32)
        grid = (grid * stride).reshape(-1, 2)
        # Two anchors per cell.
        return np.stack([grid] * 2, axis=1).reshape(-1, 2)

    def detect(self, bgr):
        """Boxes, landmarks and scores. bgr is any size; it is fitted into 640 x 480."""
        height, width = bgr.shape[:2]
        scale = min(WIDTH / width, HEIGHT / height)
        new_w, new_h = int(width * scale), int(height * scale)
        canvas = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = bgr if (new_w, new_h) == (width, height) else cv2.resize(bgr, (new_w, new_h))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128, (WIDTH, HEIGHT), (127.5, 127.5, 127.5), swapRB=True)
        self.det_req.infer({0: blob})
        # 9 outputs: scores (1 column), box distances (4) and landmarks (10),
        # each per stride; the stride with the most rows is 8.
        by_width = {1: [], 4: [], 10: []}
        for i in range(len(self.det.outputs)):
            out = self.det_req.get_output_tensor(i).data
            out = out.reshape(-1, out.shape[-1])
            by_width[out.shape[1]].append(out)
        for outs in by_width.values():
            outs.sort(key=lambda a: -a.shape[0])
        all_scores, all_boxes, all_points = [], [], []
        for level, stride in enumerate((8, 16, 32)):
            scores = by_width[1][level].reshape(-1)
            keep = np.where(scores >= DET_THRESHOLD)[0]
            c = self.anchors[stride][keep]
            distances = by_width[4][level][keep] * stride
            offsets = by_width[10][level][keep] * stride
            boxes = np.stack(
                [c[:, 0] - distances[:, 0], c[:, 1] - distances[:, 1], c[:, 0] + distances[:, 2], c[:, 1] + distances[:, 3]],
                axis=-1,
            )
            points = np.stack([c[:, i % 2] + offsets[:, i] for i in range(10)], axis=-1).reshape(-1, 5, 2)
            all_scores.append(scores[keep])
            all_boxes.append(boxes)
            all_points.append(points)
        scores = np.concatenate(all_scores)
        boxes = np.concatenate(all_boxes) / scale
        points = np.concatenate(all_points) / scale
        keep = nms(boxes, scores)
        return boxes[keep], points[keep], scores[keep]

    def vector(self, bgr, points):
        """The unit ArcFace vector of the face whose landmarks are points."""
        crop = cv2.warpAffine(bgr, similarity(points.astype(np.float32), ARCFACE_POINTS), (112, 112), borderValue=0.0)
        blob = cv2.dnn.blobFromImage(crop, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        self.rec_req.infer({0: blob})
        vector = self.rec_req.get_output_tensor(0).data.reshape(-1).astype(np.float32)
        return vector / np.linalg.norm(vector)

    def find(self, bgr):
        boxes, points, scores = self.detect(bgr)
        return [
            {"box": box, "score": float(score), "vector": self.vector(bgr, p)}
            for box, p, score in zip(boxes, points, scores)
        ]


class People:
    """Enrolled people: a name and the vectors of a few photos each. A face
    takes the name of the closest vector when the cosine passes threshold."""

    def __init__(self, entries, threshold):
        self.threshold = threshold
        self.names = []
        rows = []
        for person in entries:
            for vector in person["vectors"]:
                self.names.append(person["name"])
                rows.append(vector)
        self.matrix = np.array(rows, dtype=np.float32).reshape(len(rows), 512)

    def name(self, vector):
        """(name or None, best cosine)."""
        if not self.names:
            return None, 0.0
        cosines = self.matrix @ vector
        best = int(np.argmax(cosines))
        score = float(cosines[best])
        return (self.names[best] if score >= self.threshold else None), score
