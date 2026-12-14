"""Fit the fixed-slot product classifier from GroceryStoreDataset natural photos."""

import json
from pathlib import Path

import cv2
import numpy as np

LABELS = {
    34: "Tropicana Apple",
    40: "Arla Medium",
    41: "Arla Standard",
    45: "Oatly Milk",
    49: "Alpro Blueberry",
    50: "Alpro Vanilla",
}
MODEL = Path(__file__).with_name("catalog.json")


def describe(crop):
    image = cv2.resize(crop, (60, 60))
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    features = []
    for patch in (hsv, hsv[:30], hsv[30:], hsv[10:50, 10:50]):
        hist = cv2.calcHist(
            [patch], [0, 1, 2], None, [12, 3, 3], [0, 180, 0, 256, 0, 256]
        )
        features.extend(np.sqrt(hist.ravel() / max(1, hist.sum())))
    return np.array(features)


def predict(image, model):
    scores = describe(image) @ np.asarray(model["weights"])
    probs = np.exp((scores - scores.max()) * 6)
    return model["labels"][int(scores.argmax())], round(
        float(probs.max() / probs.sum()), 3
    )


def samples(root, split):
    for line in (root / (split + ".txt")).read_text().splitlines():
        path, label, _ = line.split(",")
        if int(label) in LABELS:
            yield root / path, list(LABELS).index(int(label))


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    train = list(samples(root, "train"))
    x = np.stack([describe(cv2.imread(str(path))) for path, _ in train])
    y = np.eye(len(LABELS))[[label for _, label in train]]
    w = np.linalg.solve(x.T @ x + np.eye(x.shape[1]) * 0.4, x.T @ y)
    model = {"labels": list(LABELS.values()), "weights": w.round(5).tolist()}
    test = list(samples(root, "test"))
    hits = sum(
        predict(cv2.imread(str(path)), model)[0] == model["labels"][label]
        for path, label in test
    )
    model["evaluation"] = dict(train=len(train), test=len(test), correct=hits)
    MODEL.write_text(json.dumps(model, separators=(",", ":")) + "\n")
    print(model["evaluation"])
