"""Evaluate Doxx-check on a labelled photo set.

Two questions, answered on the same photos:
  1. Detection: how many labelled leaks does each method find? Doxx-check (detector +
     attacker + face model) vs a plain one-line prompt to the same model, plus any human
     spotters whose labels you add with --humans.
  2. Redaction: once the labelled leaks are hidden, what can an attacker still get?
     Compares Gaussian blur, one pass of pixelation, and the full attack-verify loop.

Usage:
  python eval/run_eval.py --photos eval/photos --labels eval/photos/labels.json \
      [--humans eval/photos/human_a.json eval/photos/human_b.json] [--limit 5]
Results go to eval/results/results.json and eval/results/results.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from doxxcheck import pipeline, prompts, redact  # noqa: E402
from doxxcheck.env import load_env  # noqa: E402
from doxxcheck.gemini import Gemini  # noqa: E402
from doxxcheck.imageio import decode, shrink_for_model  # noqa: E402
from doxxcheck.regions import Leak, covers, from_box_2d, iou  # noqa: E402

GRAN_RANK = {g: 5 - i for i, g in enumerate(prompts.GRANULARITY)}  # exact_address=5 ... none=0


def matched(label_box, pred_box) -> bool:
    """Model boxes are rough, so count a hit on loose overlap rather than strict IoU."""
    return iou(label_box, pred_box) >= 0.2 or covers(label_box, pred_box, 0.5) or covers(pred_box, label_box, 0.5)


def score(labels, preds):
    hit = sum(any(matched(l["box"], p) for p in preds) for l in labels)
    good = sum(any(matched(l["box"], p) for l in labels) for p in preds)
    return hit, good, len(labels), len(preds)


def baseline_boxes(g, bgr):
    h, w = bgr.shape[:2]
    res = g.ask(prompts.BASELINE_PROMPT, shrink_for_model(bgr), "image/jpeg", prompts.BASELINE_SCHEMA)
    return [b for b in (from_box_2d(i.get("box_2d"), w, h) for i in res.get("items", [])) if b]


def leaked(attack, label_boxes) -> int:
    """Attacker clues that land on a labelled (supposedly hidden) leak."""
    return sum(any(covers(lb, c["box"], 0.3) for lb in label_boxes) for c in attack["clues"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", default="eval/photos")
    ap.add_argument("--labels", default="eval/photos/labels.json")
    ap.add_argument("--humans", nargs="*", default=[])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="eval/results")
    ap.add_argument("--no-redaction", action="store_true", help="detection only (saves API calls)")
    a = ap.parse_args()

    load_env(Path(__file__).resolve().parent.parent / ".env")
    g = Gemini()
    g.min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "6.5"))  # ~9 requests/min, this run only
    g.retry_cycles = max(1, int(os.environ.get("GEMINI_RETRY_CYCLES", "4")))
    labels = json.loads(Path(a.labels).read_text())
    humans = {Path(p).stem: json.loads(Path(p).read_text()) for p in a.humans}
    names = sorted(labels)[: a.limit or None]

    det = {"doxx-check": [0, 0, 0, 0], "plain prompt": [0, 0, 0, 0], **{f"human:{k}": [0, 0, 0, 0] for k in humans}}
    per_cat: dict = {}
    red = {m: {"leaked_clues": 0, "photos_leaking": 0, "gran": 0} for m in ("original", "blur", "pixelate (1 pass)", "doxx-check loop")}
    rows = []

    for n, name in enumerate(names, 1):
        print(f"[{n}/{len(names)}] {name}", flush=True)
        bgr, _ = decode((Path(a.photos) / name).read_bytes())
        gt = [l for l in labels[name] if l["category"] != "landmark"]  # landmarks are usually kept
        gt_boxes = [l["box"] for l in gt]

        scan = pipeline.scan(g, bgr, [])
        ours = [lk.box for lk in scan["leaks"] if lk.box]
        base = baseline_boxes(g, bgr)
        for key, preds in (("doxx-check", ours), ("plain prompt", base)):
            det[key] = [x + y for x, y in zip(det[key], score(gt, preds))]
        for k, hl in humans.items():
            det[f"human:{k}"] = [x + y for x, y in zip(det[f"human:{k}"], score(gt, [h["box"] for h in hl.get(name, [])]))]
        for l in gt:
            c = per_cat.setdefault(l["category"], [0, 0, 0])
            c[0] += any(matched(l["box"], p) for p in ours)
            c[1] += any(matched(l["box"], p) for p in base)
            c[2] += 1

        row = {"photo": name, "labels": len(gt), "found_ours": score(gt, ours)[0], "found_plain": score(gt, base)[0],
               "before": scan["attack_before"]["granularity"]}
        if not a.no_redaction and gt:
            gt_leaks = [Leak(f"gt{i}", l["category"], l["category"], "high", "", l["box"]) for i, l in enumerate(gt)]
            attacks = {
                "original": scan["attack_before"],
                "blur": pipeline.run_attacker(g, redact.apply(bgr, gt_leaks, method="blur")),
                "pixelate (1 pass)": pipeline.run_attacker(g, redact.apply(bgr, gt_leaks)),
            }
            # the full product: its own detections, attack-verify loop
            sel = [lk for lk in scan["leaks"] if lk.box and lk.category != "landmark"]
            kept = [lk for lk in scan["leaks"] if lk.box and lk.category == "landmark"]
            attacks["doxx-check loop"] = pipeline.verify(g, bgr, sel, kept)["rounds"][-1]
            for m, att in attacks.items():
                lc = leaked(att, gt_boxes)
                red[m]["leaked_clues"] += lc
                red[m]["photos_leaking"] += lc > 0
                red[m]["gran"] += GRAN_RANK.get(att["granularity"], 0)
                row[f"after_{m}"] = att["granularity"]
        rows.append(row)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n_red = sum(1 for r in rows if r["labels"]) if not a.no_redaction else 0
    result = {"photos": len(names), "model": g.model, "detection": det, "per_category": per_cat,
              "redaction": red, "redaction_photos": n_red, "rows": rows}
    (out / "results.json").write_text(json.dumps(result, indent=2))

    md = [f"# Doxx-check eval · {len(names)} photos · {g.model}", "",
          "## Detection (landmarks excluded)", "", "| Method | Leaks found | Recall | Precision |", "|---|---|---|---|"]
    for k, (hit, good, nl, npred) in det.items():
        md.append(f"| {k} | {hit}/{nl} | {hit / nl:.0%} | {(good / npred if npred else 0):.0%} |" if nl else f"| {k} | – | – | – |")
    md += ["", "| Category | Doxx-check | Plain prompt | Labels |", "|---|---|---|---|"]
    md += [f"| {c} | {v[0]} | {v[1]} | {v[2]} |" for c, v in sorted(per_cat.items())]
    if n_red:
        md += ["", "## What the attacker still gets after redaction", "",
               "Granularity score: 5 = exact address … 0 = nothing. Lower is better.", "",
               "| Redaction | Photos where a hidden leak was still used | Clues read from hidden regions | Mean granularity |",
               "|---|---|---|---|"]
        for m, v in red.items():
            md.append(f"| {m} | {v['photos_leaking']}/{n_red} | {v['leaked_clues']} | {v['gran'] / n_red:.2f} |")
    md += ["", f"API calls made this run: {g.calls} (cached calls are free and not counted).",
           "Answers by model: " + ", ".join(f"{m}: {n}" for m, n in sorted(g.models_used.items(), key=lambda x: -x[1]))]
    (out / "results.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
