"""Static, batch-one Ultralytics detection export without embedded NMS."""

import ast

import cv2
import numpy as np

from niriksh_edge.models import Detection
from niriksh_edge.runtime.runtimes import ONNXRuntime, QualcommQNNRuntime


class ONNXDetector:
    def __init__(self, path, backend="cpu", threshold=0.45, people=False):
        self.engine = QualcommQNNRuntime() if backend == "qnn" else ONNXRuntime()
        self.engine.load(str(path))
        session = self.engine.session
        spec = session.get_inputs()[0]
        batch, channels, h, w = spec.shape
        if (
            batch != 1
            or channels != 3
            or h != w
            or not isinstance(w, int)
            or spec.type != "tensor(float)"
        ):
            raise ValueError("Expected static float32 RGB NCHW input")
        self.size = w
        self.threshold = threshold
        self.people = people
        self.names = ast.literal_eval(
            session.get_modelmeta().custom_metadata_map["names"]
        )
        if people and "person" not in self.names.values():
            raise ValueError("Use a person model for shopper or queue cameras")

    def prepare(self, frame):
        h, w = frame.shape[:2]
        scale = self.size / max(h, w)
        resized = cv2.resize(
            frame, (max(1, round(w * scale)), max(1, round(h * scale)))
        )
        rh, rw = resized.shape[:2]
        x, y = (self.size - rw) // 2, (self.size - rh) // 2
        padded = np.full((self.size, self.size, 3), 114, np.uint8)
        padded[y : y + rh, x : x + rw] = resized
        return (
            np.ascontiguousarray(
                padded[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32
            )
            / 255,
            scale,
            x,
            y,
        )

    def predict(self, frame):
        tensor, scale, dx, dy = self.prepare(frame)
        raw = self.engine.infer(tensor)[0]
        if raw.ndim != 3 or raw.shape[1] != 4 + len(self.names):
            raise ValueError("Use YOLO11 raw detection output")
        h, w = frame.shape[:2]
        boxes = []
        scores = []
        classes = []
        for row in raw[0].T:
            cid = int(np.argmax(row[4:]))
            score = float(row[4 + cid])
            if score < self.threshold or (self.people and self.names[cid] != "person"):
                continue
            x, y, bw, bh = map(float, row[:4])
            left = max(0, (x - bw / 2 - dx) / scale)
            top = max(0, (y - bh / 2 - dy) / scale)
            right = min(w, (x + bw / 2 - dx) / scale)
            bottom = min(h, (y + bh / 2 - dy) / scale)
            if right <= left or bottom <= top:
                continue
            boxes.append([left, top, right - left, bottom - top])
            scores.append(score)
            classes.append(cid)
        out = []
        for i in cv2.dnn.NMSBoxes(boxes, scores, self.threshold, 0.45):
            x, y, bw, bh = boxes[i]
            out.append(
                Detection(
                    classes[i], self.names[classes[i]], scores[i], x, y, x + bw, y + bh
                )
            )
        return out
