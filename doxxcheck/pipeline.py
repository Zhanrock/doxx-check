"""Scan a photo for leaks, then redact and verify by attacking the redacted output."""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List

import numpy as np

from . import prompts, redact
from .faces import detect_faces
from .gemini import Gemini
from .imageio import shrink_for_model
from .regions import Leak, coverage, covers, dedupe, from_box_2d, iou, is_scene, pad

SPEC_TO_SEV = {"high": "high", "medium": "medium", "low": "low"}
SAFE_GRANULARITY = {"none", "country", "city", "neighbourhood"}  # same bar as the audit


def run_detector(g: Gemini, bgr: np.ndarray) -> List[Leak]:
    h, w = bgr.shape[:2]
    res = g.ask(prompts.DETECTOR_PROMPT, shrink_for_model(bgr), "image/jpeg", prompts.DETECTOR_SCHEMA)
    out = []
    for i, d in enumerate(res.get("leaks", [])):
        box = from_box_2d(d.get("box_2d"), w, h)
        if box:
            out.append(Leak(f"det-{i}", d.get("label", "?"), d.get("category", "other"),
                            d.get("severity", "medium"), d.get("reason", ""), box))
    return out


def run_attacker(g: Gemini, bgr: np.ndarray) -> Dict:
    h, w = bgr.shape[:2]
    res = g.ask(prompts.ATTACKER_PROMPT, shrink_for_model(bgr), "image/jpeg", prompts.ATTACKER_SCHEMA)
    clues = []
    for c in res.get("clues", []):
        box = from_box_2d(c.get("box_2d"), w, h)
        if box:
            clues.append({"what": c.get("what", ""), "box": box, "specificity": c.get("specificity", "medium")})
    return {
        "clues": clues,
        "location_guess": res.get("location_guess", ""),
        "granularity": res.get("granularity", "none"),
        "confidence": float(res.get("confidence", 0) or 0),
    }


def scan(g: Gemini, bgr: np.ndarray, exif: List[Leak]) -> Dict:
    """Detector + attacker on the original run in parallel; their findings are merged."""
    h, w = bgr.shape[:2]
    with ThreadPoolExecutor(2) as ex:
        f_det = ex.submit(run_detector, g, bgr)
        f_att = ex.submit(run_attacker, g, bgr)
        leaks, attack = f_det.result(), f_att.result()

    for j, fb in enumerate(detect_faces(bgr)):
        if not any(lk.box and iou(lk.box, fb) > 0.3 for lk in leaks):
            leaks.append(Leak(f"face-{j}", "Face", "face", "high",
                              "Faces can be matched to social media profiles by face search.", fb,
                              source="face_model"))

    for k, c in enumerate(attack["clues"]):
        if not any(lk.box and covers(pad(lk.box, w, h), c["box"]) for lk in leaks):
            leaks.append(Leak(f"att-{k}", c["what"][:60], "other", SPEC_TO_SEV.get(c["specificity"], "medium"),
                              f"The attacker model used this: {c['what']}", c["box"], source="attacker"))

    leaks = dedupe(leaks)
    for lk in leaks:
        if lk.box and is_scene(lk.box, w, h):
            lk.category = "scene"
            lk.reason = (lk.reason + " This covers most of the photo, so hiding it would ruin it. "
                         "If this place shouldn't be linked to you, don't post this photo.").strip()
    return {"width": w, "height": h, "leaks": exif + leaks, "attack_before": attack}


def verify(g: Gemini, bgr: np.ndarray, selected: List[Leak], kept: List[Leak],
           max_rounds: int = 3) -> Dict:
    """Redact, attack the result, and escalate or add regions until the attacker comes up empty.

    `kept` are leaks the user chose not to redact; attacker clues inside them are reported as
    accepted risk instead of being redacted automatically.
    """
    h, w = bgr.shape[:2]
    leaks = [copy.copy(lk) for lk in selected if lk.box]
    for lk in leaks:  # smallest edit first; the attack loop escalates only if needed
        lk.level = redact.TEXT_ONLY if lk.category == "scene" else redact.start_level(lk.box, w, h)
    scene_clues = []
    kept_boxes = [pad(lk.box, w, h) for lk in kept if lk.box]
    rounds = []
    for r in range(max_rounds + 1):
        out, edited_boxes = redact.apply_with_boxes(bgr, leaks)
        att = run_attacker(g, out)
        accepted = [c for c in att["clues"] if any(covers(kb, c["box"]) for kb in kept_boxes)
                    or is_scene(c["box"], w, h)]  # whole-scene clues can't be hidden without ruining the photo
        live = [c for c in att["clues"] if c not in accepted]
        rnd = {"round": r, **att, "accepted": accepted, "escalated": [], "added": []}
        rounds.append(rnd)
        if not live or r == max_rounds:
            break
        changed = False
        for c in live:
            hit = [lk for lk in leaks if covers(pad(lk.box, w, h), c["box"])]
            for lk in hit:
                if is_scene(lk.box, w, h) or redact.over_budget(lk.box, w, h):
                    continue  # too big to pixelate whole without ruining the photo
                if lk.level < redact.MAX_LEVEL and lk.id not in rnd["escalated"]:
                    lk.level += 1
                    rnd["escalated"].append(lk.id)
                    changed = True
            if not hit:
                nid = f"auto-{r}-{len(rnd['added'])}"
                leaks.append(Leak(nid, c["what"][:60], "other", SPEC_TO_SEV.get(c["specificity"], "medium"),
                                  f"Found by the attacker after redaction: {c['what']}", c["box"],
                                  source="attacker"))
                rnd["added"].append(nid)
                changed = True
        if not changed:
            break  # everything the attacker sees is already at solid fill
    final = rounds[-1]
    live_final = [c for c in final["clues"] if c not in final["accepted"]]
    # verified = the attacker found nothing outside regions the user chose to keep
    verified = not live_final and (bool(final["accepted"]) or final["granularity"] in SAFE_GRANULARITY)
    hidden = coverage(edited_boxes, w, h)
    return {"image": out, "leaks": leaks, "rounds": rounds, "verified": verified,
            "residual": live_final, "accepted": final["accepted"], "hidden_fraction": round(hidden, 3)}
