"""Decode uploads, read EXIF leaks, and re-encode without any metadata."""
from __future__ import annotations

import io
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from .regions import Leak

GPS_IFD = 0x8825
EXIF_IFD = 0x8769


def decode(data: bytes) -> Tuple[np.ndarray, Image.Image]:
    """Return a BGR array (orientation applied) and the original PIL image (for EXIF)."""
    pil = Image.open(io.BytesIO(data))
    upright = ImageOps.exif_transpose(pil).convert("RGB")
    return cv2.cvtColor(np.array(upright), cv2.COLOR_RGB2BGR), pil


def _dms(v) -> float:
    d, m, s = (float(x) for x in v)
    return d + m / 60 + s / 3600


def exif_leaks(pil: Image.Image) -> List[Leak]:
    exif = pil.getexif()
    leaks: List[Leak] = []
    gps = exif.get_ifd(GPS_IFD)
    if gps and 2 in gps and 4 in gps:
        try:
            lat = _dms(gps[2]) * (-1 if gps.get(1) == "S" else 1)
            lon = _dms(gps[4]) * (-1 if gps.get(3) == "W" else 1)
            leaks.append(Leak("exif-gps", f"GPS {lat:.5f}, {lon:.5f}", "metadata", "high",
                              "The file itself stores where it was taken, accurate to a few metres.",
                              None, source="exif"))
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    sub = exif.get_ifd(EXIF_IFD)
    when = sub.get(36867) or exif.get(306)
    model = " ".join(str(x) for x in (exif.get(271), exif.get(272)) if x)
    if when or model:
        bits = ", ".join(b for b in (model, str(when) if when else "") if b)
        leaks.append(Leak("exif-device", f"Device / time: {bits}", "metadata", "low",
                          "Camera model and timestamp help link this photo to your other posts.",
                          None, source="exif"))
    return leaks


def encode_clean(bgr: np.ndarray, fmt: str = "jpeg", quality: int = 92) -> bytes:
    """Re-encode from pixels only, so no EXIF/GPS/XMP survives."""
    ext = ".png" if fmt == "png" else ".jpg"
    params = [] if fmt == "png" else [cv2.IMWRITE_JPEG_QUALITY, quality]
    ok, buf = cv2.imencode(ext, bgr, params)
    if not ok:
        raise ValueError("encode failed")
    return buf.tobytes()


def shrink_for_model(bgr: np.ndarray, max_side: int = 1600) -> bytes:
    """Smaller JPEG for API calls; box coordinates are normalised, so scale doesn't matter."""
    h, w = bgr.shape[:2]
    s = min(1.0, max_side / max(h, w))
    if s < 1.0:
        bgr = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return encode_clean(bgr, quality=88)
