# Eval set

The point of the eval is one table a judge can't argue with: what Doxx-check catches that a plain "what's private in this photo?" prompt misses, and what an attacker still gets after blur vs after Doxx-check.

## Building the photo set (about 2 hours)

Take **25–35 photos of your own** on a phone, the way people actually post: selfies, food, a desk, a street, a bus stop, a void deck, a room. Plant one to four leaks in most of them. Mix easy and hard:

| Easy | Hard |
|---|---|
| house or unit number on a door | block number far in the background |
| parcel or mail label on a table | reflection in sunglasses, a window or a phone screen |
| bus stop name, MRT sign | bus route number on a passing bus |
| street sign | school or company crest on a uniform, lanyard or bag |
| laptop screen with readable text | boarding pass or ticket barcode at an angle |

Rules:
- Only your own photos, only people who agreed, and no one else's real address or documents. Use your own items or obvious fakes.
- Keep a few photos with **no** leaks, so precision means something.
- Leave GPS location on in the camera for a few of them, so the metadata check shows up.
- Put the files in `eval/photos/`. This folder is git-ignored; only the results get committed.

## Labelling (about 30 minutes)

Run `python app.py`, open `http://localhost:8000/label`, load the folder, drag a box around each leak, pick its category, and export `labels.json` into `eval/photos/`.

**Human baseline (optional, strengthens the result):** ask two or three friends to open the same page, spend at most 30 seconds per photo, and box everything they think gives the location away. Save each export as `eval/photos/human_<name>.json` and pass them with `--humans`.

## Running

```bash
python eval/run_eval.py --photos eval/photos --labels eval/photos/labels.json \
    --humans eval/photos/human_a.json eval/photos/human_b.json
```

It spaces API calls about 6.5 s apart to stay inside free-tier limits, so 30 photos take a while and use roughly 200–270 requests. If the daily quota runs out, run it again the next day: every finished call is cached, so it picks up where it stopped. `--limit 5` does a quick trial run, and `--no-redaction` measures detection only (about a third of the calls).

## What it measures

- **Detection recall and precision** for Doxx-check, the plain one-line prompt, and each human. A labelled leak counts as found if any predicted box overlaps it loosely, since model boxes are rough. Landmarks are left out, because they're kept by design.
- **Redaction:** with every labelled leak hidden, how often the attacker still reads a clue from a hidden region, and how specific its location guess is (5 = exact address … 0 = nothing), for blur, one pass of pixelation, and the full Doxx-check loop.
