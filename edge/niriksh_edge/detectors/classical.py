from typing import Any
from niriksh_edge.detectors.base import Detector
from niriksh_edge.models import Detection


class ContourProductDetector(Detector):
    """Training-free generic occupied-region detector for fixed shelf views.

    It detects visually bounded product-like regions, not SKUs. Tune minimum area and
    aspect ratio per camera; use a trained detector when accuracy requirements demand it.
    """

    def __init__(self, min_area=400, max_area_ratio=0.35):
        self.min_area = min_area
        self.max_area_ratio = max_area_ratio

    def predict(self, frame: Any) -> list[Detection]:
        import cv2

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(gray, 40, 120)
        edges = cv2.morphologyEx(
            edges, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        )
        contours, _ = cv2.findContours(
            edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        height, width = gray.shape
        out = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = w * h
            ratio = w / max(1, h)
            if (
                self.min_area <= area <= width * height * self.max_area_ratio
                and 0.15 <= ratio <= 4
            ):
                confidence = min(0.9, 0.5 + area / (width * height))
                out.append(
                    Detection(0, "product_region", confidence, x, y, x + w, y + h)
                )
        return out


class PedestrianDetector(Detector):
    """Offline full-body baseline for upright shopper footage."""

    def __init__(self):
        import cv2

        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def predict(self, frame):
        import cv2
        import math

        h, w = frame.shape[:2]
        scale = min(1, 960 / w)
        if h * scale < 128 or w * scale < 64:
            return []
        small = cv2.resize(frame, (round(w * scale), round(h * scale)))
        boxes, scores = self.hog.detectMultiScale(
            small, winStride=(8, 8), padding=(8, 8), scale=1.06
        )
        result = []
        if len(boxes):
            for i in cv2.dnn.NMSBoxes(boxes, scores, 0.2, 0.4):
                x, y, bw, bh = map(float, boxes[i])
                result.append(
                    Detection(
                        0,
                        "person",
                        1 / (1 + math.exp(-float(scores[i]))),
                        x / scale,
                        y / scale,
                        (x + bw) / scale,
                        (y + bh) / scale,
                    )
                )
        return result
