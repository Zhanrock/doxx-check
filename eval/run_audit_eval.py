"""Persona eval for the profile audit: is the attacker's home guess actually RIGHT, and does fixing work?

Layout: eval/personas/<name>/ holds that persona's posts plus truth.json:
    {"home": "Blk 123 Jurong West St 41, Singapore 640123",
     "order": ["01.jpg", "02.jpg", ...]}          # optional; default = sorted file names
For each persona it reports the most specific CORRECT level (a text-only judge call compares
the guess with the truth) for: the best single post on its own, all posts together, and all
posts after Doxx-check's fix. A confident wrong guess scores "none".

Usage: python eval/run_audit_eval.py --personas eval/personas
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from doxxcheck import audit, prompts  # noqa: E402
from doxxcheck.env import load_env  # noqa: E402
from doxxcheck.gemini import Gemini, GeminiError  # noqa: E402
from doxxcheck.imageio import decode  # noqa: E402

LABEL = {"exact_address": "exact building", "street": "street", "neighbourhood": "neighbourhood",
         "city": "city", "country": "country", "none": "nothing"}
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def judged(g: Gemini, truth: str, guess: str) -> str:
    if not guess.strip():
        return "none"
    res = g.ask(prompts.JUDGE_PROMPT.format(truth=truth, guess=guess), None, "image/jpeg", prompts.JUDGE_SCHEMA, 0.0)
    return res.get("correct_level", "none")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--personas", default="eval/personas")
    ap.add_argument("--out", default="eval/results")
    ap.add_argument("--skip-single", action="store_true", help="skip the per-post baseline (saves n calls per persona)")
    a = ap.parse_args()

    load_env(Path(__file__).resolve().parent.parent / ".env")
    g = Gemini()
    # free-tier pacing for this run only (not process-wide): ~9 calls/min, and wait out busy spells
    g.min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "6.5"))
    g.retry_cycles = max(1, int(os.environ.get("GEMINI_RETRY_CYCLES", "4")))
    rows = []

    def write(rows):
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "audit_results.json").write_text(json.dumps({"model": g.model, "models_used": g.models_used, "rows": rows}, indent=2))
        md = [f"# Profile audit eval · {len(rows)} personas · {g.model}", "",
              "Most specific level at which the attacker's home guess was CORRECT (judged against the true address).", "",
              "| Persona | Posts | Best single post | All posts together | After Doxx-check fix | Posts edited |",
              "|---|---|---|---|---|---|"]
        for r in rows:
            if "error" in r:
                md.append(f"| {r['persona']} | {r['posts']} | failed: {r['error'][:80]} | | | |")
                continue
            md.append(f"| {r['persona']} | {r['posts']} | {LABEL[r['best_single_correct']] if not a.skip_single else '–'} | "
                      f"{LABEL[r['together_correct']]} | {LABEL[r['after_fix_correct']]} | {r['posts_edited']} |")
        md += ["", "Correct level as posts accumulate (the narrowing curve):", ""]
        for r in rows:
            if "checkpoints" in r:
                md.append(f"- {r['persona']}: " + " -> ".join(f"after {c['k']}: {LABEL[c.get('correct', 'none')]}"
                                                              for c in r["checkpoints"]))
        md += ["", f"API calls made this run: {g.calls} (cached calls are free and not counted).",
               "Answers by model: " + ", ".join(f"{m}: {n}" for m, n in sorted(g.models_used.items(), key=lambda x: -x[1])),
               "If most answers came from a fallback model, rerun later for the main model's numbers."]
        (out / "audit_results.md").write_text("\n".join(md) + "\n")
        return md

    for d in sorted(p for p in Path(a.personas).iterdir()
                    if p.is_dir() and not p.name.startswith("_") and (p / "truth.json").exists()):
        truth = json.loads((d / "truth.json").read_text())
        names = truth.get("order") or sorted(f.name for f in d.iterdir() if f.suffix.lower() in EXTS)
        bgrs = [decode((d / n).read_bytes())[0] for n in names]
        print(f"{d.name}: {len(bgrs)} posts", flush=True)

        try:
            best_single = "none"
            if not a.skip_single:
                for b in bgrs:
                    lvl = judged(g, truth["home"], audit.run_cross(g, [b])["guess"])
                    if audit.rank(lvl) > audit.rank(best_single):
                        best_single = lvl

            res = audit.audit(g, bgrs)
            for c in res["checkpoints"]:  # the narrowing curve, scored on correctness, not the model's claim
                c["correct"] = judged(g, truth["home"], c.pop("guess"))
            final = res["final"]
            together = judged(g, truth["home"], final["guess"])
            fx = audit.fix(g, bgrs, final)
            after = judged(g, truth["home"], fx["after"]["guess"])
            rows.append({
                "persona": d.name, "posts": len(bgrs),
                "best_single_correct": best_single,
                "together_claimed": final["granularity"], "together_correct": together,
                "after_fix_claimed": fx["after"]["granularity"], "after_fix_correct": after,
                "posts_edited": sum(1 for lks in fx["leaks"].values() if lks),
                "checkpoints": res["checkpoints"],
            })

        except GeminiError as e:
            print(f"  {d.name} failed: {e}", flush=True)
            rows.append({"persona": d.name, "posts": len(bgrs), "error": str(e)[:200]})
        write(rows)

    print("\n".join(write(rows)))


if __name__ == "__main__":
    main()
