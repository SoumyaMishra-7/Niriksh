"""Stateless shelf lab. Only the selected shelf crop is decoded in memory."""

import json
import sys
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "edge"))
from niriksh_edge.detectors.classical import ContourProductDetector
from retail.catalog import MODEL, predict

catalog = json.loads(MODEL.read_text())


def scan(raw, slots, expected):
    if not -1 <= slots <= 20 or len(expected) > 20:
        raise HTTPException(422, "Use at most 20 slots")
    if not raw.startswith(b"\xff\xd8") or len(raw) > 1_500_000:
        raise HTTPException(422, "Expected a small JPEG crop")
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(raw)) as img:
            if img.width * img.height > 2000000 or min(img.size) < max(8, slots):
                raise HTTPException(422, "Invalid crop dimensions")
            frame = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2BGR)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Invalid JPEG") from exc
    h, w = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    light = float(gray.mean())
    if light < 18 or light > 248:
        return dict(status="Check exposure", boxes=[], visible=0, empty=[], wrong=0)
    if light < 70:
        frame = cv2.convertScaleAbs(frame, alpha=min(2, 100 / light))
    boxes = []
    empty = []
    if slots == -1:
        for d in tiles().predict(frame):
            x, y, x2, y2 = d.bbox
            boxes.append(
                dict(
                    x=x / w,
                    y=y / h,
                    w=(x2 - x) / w,
                    h=(y2 - y) / h,
                    label=d.class_name,
                    score=round(d.confidence, 3),
                    wrong=False,
                )
            )
    elif slots:
        for i, patch in enumerate(np.array_split(frame, slots, axis=1)):
            if patch.std(axis=(0, 1)).mean() < 9:
                empty.append(i + 1)
                continue
            label, score = predict(patch, catalog)
            target = expected[i] if i < len(expected) else ""
            known = score >= 0.55
            boxes.append(
                dict(
                    x=i / slots,
                    y=0,
                    w=1 / slots,
                    h=1,
                    label=label if known else "Uncertain",
                    score=score,
                    wrong=bool(target and known and label != target),
                )
            )
    else:
        for d in ContourProductDetector(min_area=max(70, w * h * 0.002)).predict(frame)[
            :100
        ]:
            x, y, x2, y2 = d.bbox
            boxes.append(
                dict(
                    x=x / w,
                    y=y / h,
                    w=(x2 - x) / w,
                    h=(y2 - y) / h,
                    label="Region",
                    score=d.confidence,
                    wrong=False,
                )
            )
    return dict(
        status="Review" if any(b["label"] == "Uncertain" for b in boxes) else "OK",
        boxes=boxes,
        empty=empty,
        visible=len(boxes),
        wrong=sum(b["wrong"] for b in boxes),
    )


@lru_cache(maxsize=1)
def tiles():
    from niriksh_edge.detectors.onnx import ONNXDetector

    return ONNXDetector(
        Path(__file__).resolve().parents[2] / "edge/models/tiles.onnx", threshold=0.2
    )
