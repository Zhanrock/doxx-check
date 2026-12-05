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
EDIT_BUDGET = float(os.environ.get("DOXX_EDIT_BUDGET", "0.12"))  # a region bigger than this share of the photo is never pixelated whole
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


def _model():
    global _text_model
    if _text_model is None:
        m = cv2.dnn_TextDetectionModel_DB(cv2.dnn.readNet(str(TEXT_MODEL)))
        m.setBinaryThreshold(0.3).setPolygonThreshold(0.5).setMaxCandidates(200).setUnclipRatio(2.0)
        _text_model = m
    return _text_model


def _detect(img: np.ndarray, box: List[int], size: int) -> List[List[int]]:
    """Detect text in one crop, scaled so its longer side is about `size` px (small crops are upscaled)."""
    x1, y1, x2, y2 = box
    roi = img[y1:y2, x1:x2]
    rh, rw = roi.shape[:2]
    if rh < 8 or rw < 8:
        return []
    s = size / float(max(rh, rw))
    iw, ih = max(32, int(rw * s) // 32 * 32), max(32, int(rh * s) // 32 * 32)
    m = _model()
    m.setInputParams(1.0 / 255.0, (iw, ih), (122.68, 116.67, 104.01), True)
    polys, _ = m.detect(roi)
    out = []
    for poly in polys:
        x, y, bw, bh = cv2.boundingRect(np.array(poly, np.int32))
        out.append([x1 + x, y1 + y, x1 + x + bw, y1 + y + bh])
    return out


def text_boxes_in(img: np.ndarray, box: List[int]) -> List[List[int]]:
    """Text lines inside a region, searched up close: small plates (a block number) vanish when the
    whole photo is shrunk for detection, so the region is searched at full resolution, in tiles if large."""
    if not text_available():
        return []
    x1, y1, x2, y2 = box
    tile, step = 800, 640
    found = []
    if max(x2 - x1, y2 - y1) <= tile:
        found = _detect(img, box, 736)
    else:
        for ty in range(y1, max(y1 + 1, y2 - 160), step):
            for tx in range(x1, max(x1 + 1, x2 - 160), step):
                found += _detect(img, [tx, ty, min(x2, tx + tile), min(y2, ty + tile)], 736)
    inside = [t for t in found if area(t) and inter(box, t) / area(t) > 0.5]
    merged: List[List[int]] = []  # merge overlapping hits from neighbouring tiles
    for t in sorted(inside):
        for m in merged:
            if inter(m, t) > 0:
                m[:] = [min(m[0], t[0]), min(m[1], t[1]), max(m[2], t[2]), max(m[3], t[3])]
                break
        else:
            merged.append(list(t))
    return merged


def over_budget(box, w: int, h: int) -> bool:
    return area(box) / float(w * h) > EDIT_BUDGET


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
    for lk in leaks:
        if not lk.box:
            continue
        b = pad(lk.box, w, h)
        if method == "blur":
            out = blur(out, b); changed.append(b); continue
        if lk.level <= TEXT_ONLY or over_budget(b, w, h):
            inside = text_boxes_in(bgr, b)  # detect on the original, before other edits
            for t in inside:
                tb = pad(t, w, h, frac=0.2, min_px=3)
                out = pixelate(out, tb, 2)  # 3 cells across a text line: unreadable, still local
                changed.append(tb)
            if inside or over_budget(b, w, h):
                continue  # never pixelate a region bigger than the edit budget whole
            # small region with no text found: fall through to pixelating it whole
        out = pixelate(out, b, max(0, lk.level))
        changed.append(b)
    return out, changed


def apply(bgr: np.ndarray, leaks: Iterable, method: str = "pixelate") -> np.ndarray:
    return apply_with_boxes(bgr, leaks, method)[0]
