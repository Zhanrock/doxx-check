"""Redaction by size-relative pixelation, with escalation levels, starting with the smallest edit.

Level -1 ("text only") hides just the readable text inside a flagged region (signs, numbers,
labels), found with a small offline text detector. The attack-verify loop checks whether that was
enough; only if the attacker still uses the region does it escalate to pixelating all of it.

Why not blur: blurred faces and text can be recovered or re-identified (McPherson et al.,
"Defeating Image Obfuscation with Convolutional Networks", 2016), and our own experiments
agree. Why size-relative: a fixed block size in pixels protects a small face and leaks a
large one, so blocks are set by how many cells span the region's shorter side.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import cv2
import numpy as np

from .regions import area, inter, pad

TEXT_MODEL = Path(os.environ.get("TEXT_MODEL", Path(__file__).parent.parent / "models" / "text_detection_en_ppocrv3_2023may.onnx"))
TEXT_ONLY = -1  # level: hide only the text inside the region
_text_model = None


def text_available() -> bool:
    return TEXT_MODEL.exists()


def text_boxes(img: np.ndarray) -> List[List[int]]:
    """Bounding boxes of text lines in the image (PP-OCRv3 via OpenCV). Empty if the model is missing."""
    global _text_model
    if not text_available():
        return []
    if _text_model is None:
        m = cv2.dnn_TextDetectionModel_DB(cv2.dnn.readNet(str(TEXT_MODEL)))
        m.setBinaryThreshold(0.3).setPolygonThreshold(0.5).setMaxCandidates(200).setUnclipRatio(2.0)
        m.setInputParams(1.0 / 255.0, (736, 736), (122.68, 116.67, 104.01), True)
        _text_model = m
    polys, _ = _text_model.detect(img)
    h, w = img.shape[:2]
    out = []
    for p in polys:
        x, y, bw, bh = cv2.boundingRect(np.array(p, np.int32))
        out.append([max(0, x), max(0, y), min(w, x + bw), min(h, y + bh)])
    return out


def start_level(box, w: int, h: int, min_frac: float = 0.04) -> int:
    """Big regions start text-only (if the text model is present); small ones are pixelated whole."""
    return TEXT_ONLY if text_available() and area(box) / float(w * h) > min_frac else 0

# cells across the shorter side at each escalation level; None = solid fill
LEVELS = [6, 4, 3, None]
MAX_LEVEL = len(LEVELS) - 1


def pixelate(img: np.ndarray, box: List[int], level: int) -> np.ndarray:
    x1, y1, x2, y2 = box
    roi = img[y1:y2, x1:x2]
    rh, rw = roi.shape[:2]
    if rh < 2 or rw < 2:
        return img
    cells = LEVELS[min(level, MAX_LEVEL)]
    if cells is None:
        img[y1:y2, x1:x2] = roi.reshape(-1, 3).mean(axis=0).astype(np.uint8)
        return img
    block = max(1, min(rw, rh) // cells)
    small = cv2.resize(roi, (max(1, rw // block), max(1, rh // block)), interpolation=cv2.INTER_AREA)
    img[y1:y2, x1:x2] = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)
    return img


def blur(img: np.ndarray, box: List[int]) -> np.ndarray:
    """Gaussian blur, used only by the eval to show why blur is not offered."""
    x1, y1, x2, y2 = box
    roi = img[y1:y2, x1:x2]
    if roi.size == 0:
        return img
    k = max(3, (min(roi.shape[:2]) // 4) | 1)
    img[y1:y2, x1:x2] = cv2.GaussianBlur(roi, (k, k), 0)
    return img


def apply_with_boxes(bgr: np.ndarray, leaks: Iterable, method: str = "pixelate") -> Tuple[np.ndarray, List[List[int]]]:
    """Redact and also return the boxes actually changed (for honest coverage numbers)."""
    out = bgr.copy()
    h, w = out.shape[:2]
    changed: List[List[int]] = []
    texts: Optional[List[List[int]]] = None
    for lk in leaks:
        if not lk.box:
            continue
        b = pad(lk.box, w, h)
        if method == "blur":
            out = blur(out, b); changed.append(b); continue
        if lk.level <= TEXT_ONLY:
            if texts is None:
                texts = text_boxes(bgr)  # detect on the original, before other edits
            inside = [t for t in texts if area(t) and inter(b, t) / area(t) > 0.5]
            if inside:
                for t in inside:
                    tb = pad(t, w, h, frac=0.2, min_px=3)
                    out = pixelate(out, tb, 2)  # 3 cells across a text line: unreadable, still local
                    changed.append(tb)
                continue
            # no text found: fall through to pixelating the whole region
        out = pixelate(out, b, max(0, lk.level))
        changed.append(b)
    return out, changed


def apply(bgr: np.ndarray, leaks: Iterable, method: str = "pixelate") -> np.ndarray:
    return apply_with_boxes(bgr, leaks, method)[0]
