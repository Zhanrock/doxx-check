"""Profile audit: what can an attacker learn about where you live from ALL your posts together?

One photo rarely gives a home away; a dozen often do. The cross-post attacker reads every
post at once, rates which posts were keystones, and the fix loop redacts the keystone clues
and attacks again until the home estimate is no more specific than the city.

The attacker's actual guess is kept server-side (the eval needs it) and never sent to the
browser: the person auditing already knows where they live, and a stalker gets nothing.
"""
from __future__ import annotations

from typing import Dict, List

import numpy as np

from . import prompts, redact
from .gemini import Gemini
from .imageio import shrink_for_model
from .regions import Leak, covers, from_box_2d, is_scene, pad

GRAN_RANK = {g: 5 - i for i, g in enumerate(prompts.GRANULARITY)}  # exact_address=5 ... none=0
SAFE_RANK = GRAN_RANK["neighbourhood"]  # the bar: a stranger can't find your block, only your estate (decision 2026-12-01)


def rank(g: str) -> int:
    return GRAN_RANK.get(g, 0)


def run_cross(g: Gemini, bgrs: List[np.ndarray]) -> Dict:
    imgs = [shrink_for_model(b, max_side=1024) for b in bgrs]
    res = g.ask(prompts.CROSS_PROMPT, imgs, "image/jpeg", prompts.CROSS_SCHEMA)
    photos = [{"importance": "none", "clues": []} for _ in bgrs]
    for p in res.get("photos", []):
        i = int(p.get("photo", 0)) - 1
        if not 0 <= i < len(bgrs):
            continue
        h, w = bgrs[i].shape[:2]
        clues = []
        for c in p.get("clues", []):
            box = from_box_2d(c.get("box_2d"), w, h)
            if box:
                clues.append({"what": c.get("what", ""), "box": box, "specificity": c.get("specificity", "medium")})
        photos[i] = {"importance": p.get("importance", "none"), "clues": clues}
    return {"photos": photos, "granularity": res.get("granularity", "none"),
            "confidence": float(res.get("confidence", 0) or 0), "guess": res.get("home_guess", "")}


def checkpoints(n: int) -> List[int]:
    """Posting-order prefixes to attack, so the UI can show the estimate narrowing over time."""
    return sorted({max(1, round(n * j / 4)) for j in range(1, 5)})


def audit(g: Gemini, bgrs: List[np.ndarray]) -> Dict:
    steps = []
    final = None
    for k in checkpoints(len(bgrs)):
        res = run_cross(g, bgrs[:k])
        steps.append({"k": k, "granularity": res["granularity"], "confidence": res["confidence"],
                      "guess": res["guess"]})  # guess is stripped by the app; the eval judges it
        final = res
    return {"checkpoints": steps, "final": final}


def fix(g: Gemini, bgrs: List[np.ndarray], final: Dict, max_rounds: int = 3) -> Dict:
    """Redact keystone clues (falling back to supporting ones), re-attack, repeat."""
    leaks: Dict[int, List[Leak]] = {i: [] for i in range(len(bgrs))}
    cur, rounds, images = final, [], list(bgrs)
    delete: set = set()
    for r in range(max_rounds):
        if rank(cur["granularity"]) <= SAFE_RANK:
            break
        targets = [i for i, p in enumerate(cur["photos"]) if p["importance"] == "keystone" and p["clues"]]
        if not targets:
            targets = [i for i, p in enumerate(cur["photos"]) if p["importance"] == "supporting" and p["clues"]]
        changed = []
        for i in targets:
            h, w = bgrs[i].shape[:2]
            for c in cur["photos"][i]["clues"]:
                scene = is_scene(c["box"], w, h)
                hit = [lk for lk in leaks[i] if covers(pad(lk.box, w, h), c["box"])]
                if hit:
                    for lk in hit:
                        if lk.category == "scene" or redact.over_budget(lk.box, w, h):
                            delete.add(i)  # hiding the text wasn't enough; editing more would ruin the photo
                        else:
                            lk.level = min(redact.MAX_LEVEL, lk.level + 1)
                else:
                    # smallest edit first: big regions start by hiding only their text
                    lvl = redact.TEXT_ONLY if scene else redact.start_level(c["box"], w, h)
                    if scene and not redact.text_available():
                        delete.add(i)
                        continue
                    leaks[i].append(Leak(f"p{i}-{len(leaks[i])}", c["what"][:60], "scene" if scene else "other",
                                         c["specificity"], c["what"], c["box"], source="attacker", level=lvl))
            changed.append(i)
        if not changed:
            break
        images = [redact.apply(b, leaks[i]) for i, b in enumerate(bgrs)]
        cur = run_cross(g, images)
        rounds.append({"round": r, "fixed_photos": changed, "granularity": cur["granularity"],
                       "confidence": cur["confidence"]})
    verified = rank(cur["granularity"]) <= SAFE_RANK
    return {"images": images, "leaks": leaks, "rounds": rounds, "after": cur, "verified": verified,
            "delete_suggested": [] if verified else sorted(delete)}


def public(res: Dict) -> Dict:
    """Strip the attacker's guess before anything goes to the browser."""
    return {k: v for k, v in res.items() if k != "guess"}
