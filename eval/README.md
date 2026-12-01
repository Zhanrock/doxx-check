# Eval

There are two evals. The **profile audit** eval is the one that goes in the video.

## 1. Profile audit: personas (main)

### Option A: Singapore personas from Wikimedia Commons (no photo shoot)

`scripts/fetch_persona.py` builds personas from freely licensed Commons photos of one HDB estate:

```bash
python scripts/fetch_persona.py candidates "Category:Toa Payoh" --match "14-05-2024"   # download candidates
# pick 10-12 that read like one resident's feed, write eval/manifests/<name>.json
python scripts/fetch_persona.py build eval/manifests/toa-payoh.json                 # build the persona
```

`build` writes `truth.json` and an `ATTRIBUTION.md` crediting each photographer, which the CC licences require if the photos appear in the demo. These are street photos, not "at home" shots, so they test cross-post narrowing and keystones, not the window-view case. Well-known photos may also be in the model's training data.

### Option B: shoot your own (about 2–3 hours)

A persona is a fake person's feed: 10–15 photos that a real person might post over a few weeks, all built around one **fake home base**. The eval checks whether the attacker's guess about that home is actually correct, for the best single post on its own, for all posts together, and after Doxx-check's fix.

**Pick the home base:** a public place or a consenting friend's building, **never your own address**. A condo lobby, a hostel, an HDB block where a friend agreed, a dorm. Write its address down.

**Shoot 10–15 posts around it,** the way people actually post:
- 3–4 "at home" shots near a window, with the view outside (the same view in two of them is a good repeated clue)
- the nearest bus stop or station sign, once, half in frame
- a takeaway or parcel on the table with part of a label visible
- a gym, a cafe or a shop in the neighbourhood
- 3–5 harmless ones (food close-ups, a sunset, a desk) so the keystones mean something
- turn on location in the camera for one or two of them, so the GPS check shows up

**Save them** as `eval/personas/<name>/01.jpg, 02.jpg, …` in posting order, plus `truth.json`:

```json
{"home": "Blk 123 Jurong West St 41, Singapore 640123"}
```

Two or three personas make a convincing table. One persona in Bangkok (where you are now) and one built from photos you already have from Singapore works well. `eval/personas/` is git-ignored, so the photos never get committed.

**Run:** `python eval/run_audit_eval.py --personas eval/personas`. Calls are spaced about 6.5 s apart for free-tier limits; a 12-post persona uses about 25 calls. If the daily quota runs out, run it again the next day: finished calls are cached. `--skip-single` drops the per-post baseline to save calls.

## 2. Single photo: detection and blur vs pixelation (optional)

1. Take 25–35 photos with one to four planted leaks each, plus a few with none.
2. Box every leak at `http://localhost:8000/label` and export `labels.json` into `eval/photos/`.
3. Optionally, have 2–3 friends label the same photos in 30 seconds each, saved as `human_<name>.json`.
4. Run `python eval/run_eval.py --photos eval/photos --labels eval/photos/labels.json --humans eval/photos/human_*.json`.

It reports detection recall and precision vs a plain one-line prompt and the humans, and what an attacker still reads from hidden regions after blur vs pixelation vs the full loop.

Rules for both: your own photos only, people only with consent, and no one else's real address or documents.
