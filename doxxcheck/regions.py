"""Leak regions and box maths. Region shape adapted from the PrivGrad pipeline's DetectedRegion."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional

CATEGORIES = [
    "face", "address_number", "street_sign", "vehicle_plate", "transit",
    "logo_or_uniform", "document", "screen", "reflection", "landmark", "scene", "metadata", "other",
]
SEVERITIES = ["high", "medium", "low"]


@dataclass
class Leak:
    id: str
    label: str
    category: str
    severity: str
    reason: str
    box: Optional[List[int]]  # [x1, y1, x2, y2] in pixels; None for metadata leaks
    source: str = "detector"  # detector | attacker | face_model | exif
    level: int = 0            # pixelation escalation level, see redact.py

    def to_dict(self) -> dict:
        return asdict(self)


def from_box_2d(box_2d, w: int, h: int) -> Optional[List[int]]:
    """Gemini's box_2d is [ymin, xmin, ymax, xmax] normalised to 0..1000."""
    if not box_2d or len(box_2d) != 4:
        return None
    ymin, xmin, ymax, xmax = [float(v) for v in box_2d]
    x1, x2 = sorted((xmin * w / 1000, xmax * w / 1000))
    y1, y2 = sorted((ymin * h / 1000, ymax * h / 1000))
    x1, y1 = max(0, int(x1)), max(0, int(y1))
    x2, y2 = min(w, int(round(x2))), min(h, int(round(y2)))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    return [x1, y1, x2, y2]


def pad(box: List[int], w: int, h: int, frac: float = 0.08, min_px: int = 4) -> List[int]:
    x1, y1, x2, y2 = box
    p = max(min_px, int(frac * max(x2 - x1, y2 - y1)))
    return [max(0, x1 - p), max(0, y1 - p), min(w, x2 + p), min(h, y2 + p)]


def area(b) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def inter(a, b) -> int:
    return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def iou(a, b) -> float:
    i = inter(a, b)
    u = area(a) + area(b) - i
    return i / u if u else 0.0


def covers(region, clue, thresh: float = 0.3) -> bool:
    """True if `region` overlaps a meaningful share of `clue` (clue boxes from models are rough)."""
    a = area(clue)
    return a > 0 and inter(region, clue) / a >= thresh


SCENE_FRACTION = 0.35  # a region bigger than this is "the photo itself", not something to hide


def frac(box, w: int, h: int) -> float:
    return area(box) / float(w * h) if box and w and h else 0.0


def is_scene(box, w: int, h: int) -> bool:
    return frac(box, w, h) > SCENE_FRACTION


def coverage(boxes, w: int, h: int) -> float:
    """Share of the image covered by the union of boxes."""
    import numpy as np
    m = np.zeros((h, w), dtype=bool)
    for b in boxes:
        if b:
            m[b[1]:b[3], b[0]:b[2]] = True
    return float(m.mean()) if m.size else 0.0


def dedupe(leaks: List[Leak], thresh: float = 0.5) -> List[Leak]:
    """Drop leaks whose box mostly duplicates an earlier one. Earlier entries win."""
    out: List[Leak] = []
    for lk in leaks:
        if lk.box and any(o.box and iou(o.box, lk.box) >= thresh for o in out):
            continue
        out.append(lk)
    return out
