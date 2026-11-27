"""Redaction by size-relative pixelation, with escalation levels.

Why not blur: blurred faces and text can be recovered or re-identified (McPherson et al.,
"Defeating Image Obfuscation with Convolutional Networks", 2016), and our own experiments
agree. Why size-relative: a fixed block size in pixels protects a small face and leaks a
large one, so blocks are set by how many cells span the region's shorter side.
"""
from __future__ import annotations

from typing import Iterable, List

import cv2
import numpy as np

from .regions import pad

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


def apply(bgr: np.ndarray, leaks: Iterable, method: str = "pixelate") -> np.ndarray:
    out = bgr.copy()
    h, w = out.shape[:2]
    for lk in leaks:
        if not lk.box:
            continue
        b = pad(lk.box, w, h)
        out = blur(out, b) if method == "blur" else pixelate(out, b, lk.level)
    return out
