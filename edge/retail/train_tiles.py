"""Controlled composite benchmark. Box labels refer to photo tiles, not retail object boundaries."""

import random
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml
from catalog import LABELS, samples


def prepare(root, dest):
    rng = random.Random(19)
    dest.mkdir(exist_ok=True)
    for split, n in [("train", 96), ("val", 24), ("test", 24)]:
        choices = list(samples(root, split))
        for folder in ["images", "labels"]:
            (dest / folder / split).mkdir(parents=True, exist_ok=True)
        for i in range(n):
            frame = np.full((192, 192, 3), rng.randrange(35, 120), np.uint8)
            labels = []
            for j in rng.sample(range(4), rng.randint(2, 4)):
                path, k = rng.choice(choices)
                size = rng.randint(62, 87)
                x = j % 2 * 96 + rng.randrange(96 - size)
                y = j // 2 * 96 + rng.randrange(96 - size)
                frame[y : y + size, x : x + size] = cv2.resize(
                    cv2.imread(str(path)), (size, size)
                )
                labels.append(
                    f"{k} {(x + size / 2) / 192} {(y + size / 2) / 192} {size / 192} {size / 192}"
                )
            cv2.imwrite(str(dest / "images" / split / f"{i}.jpg"), frame)
            (dest / "labels" / split / f"{i}.txt").write_text("\n".join(labels))
    (dest / "data.yaml").write_text(
        yaml.safe_dump(
            dict(
                path=str(dest.resolve()),
                names=list(LABELS.values()),
                train="images/train",
                val="images/val",
                test="images/test",
            )
        )
    )


if __name__ == "__main__":
    dest = Path(sys.argv[2]).resolve()
    prepare(Path(sys.argv[1]), dest)
    from ultralytics import YOLO

    model = YOLO("yolo11n.yaml")
    model.train(
        data=str(dest / "data.yaml"),
        imgsz=192,
        epochs=24,
        batch=12,
        workers=0,
        device="cpu",
        project=str(dest / "runs"),
        name="tiles",
        pretrained=False,
        plots=False,
        amp=False,
        mosaic=0,
        scale=0.1,
        optimizer="AdamW",
        lr0=0.003,
        patience=24,
        verbose=False,
    )
    best = YOLO(str(model.trainer.best))
    print(
        "Tile test",
        best.val(
            data=str(dest / "data.yaml"),
            split="test",
            imgsz=192,
            workers=0,
            plots=False,
        ).results_dict,
    )
    best.export(format="onnx", imgsz=192, simplify=False, opset=17)
