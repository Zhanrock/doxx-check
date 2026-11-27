"""Local face pass as a backstop to the vision model.

Uses YuNet (OpenCV Zoo, MIT) when the model file is present, as in the PrivGrad pipeline;
falls back to OpenCV's bundled Haar cascade so the app still runs without the download.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List

import cv2
import numpy as np

MODEL = Path(os.environ.get("YUNET_MODEL", Path(__file__).parent.parent / "models" / "face_detection_yunet_2023mar.onnx"))


def detect_faces(bgr: np.ndarray, conf: float = 0.6) -> List[List[int]]:
    h, w = bgr.shape[:2]
    if MODEL.exists():
        det = cv2.FaceDetectorYN.create(str(MODEL), "", (w, h), score_threshold=conf, nms_threshold=0.3)
        _, faces = det.detect(bgr)
        boxes = [] if faces is None else [[int(f[0]), int(f[1]), int(f[0] + f[2]), int(f[1] + f[3])] for f in faces]
    else:
        path = Path(getattr(cv2, "data", None).haarcascades if hasattr(cv2, "data") else "") / "haarcascade_frontalface_default.xml"
        cascade = cv2.CascadeClassifier(str(path)) if path.exists() else None
        if cascade is None or cascade.empty():
            return []  # no local face model; the vision model still reports faces
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        found = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(24, 24))
        boxes = [[int(x), int(y), int(x + fw), int(y + fh)] for (x, y, fw, fh) in found]
    return [[max(0, x1), max(0, y1), min(w, x2), min(h, y2)] for x1, y1, x2, y2 in boxes]
