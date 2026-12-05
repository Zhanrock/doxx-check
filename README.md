# Doxx-check

**No single post gives your home away. A dozen of them together often do. Doxx-check attacks your recent posts the way a stalker would, finds the few posts that do the damage, fixes them, and attacks again to prove it worked.**

Built for [SLAY HACKS 2026](https://slayy-hacks.devpost.com).

## The problem

In 2019, CNA's *Why It Matters* showed how easily this happens in Singapore: from a radio DJ's social media posts alone, they pinned down his running route, the street he lives on and the layout of his home ([CNA, 9 Jan 2019](https://computing.smu.edu.sg/sites/scis.smu.edu.sg/files/news/20190109-CNA-News-Why.pdf)). Doxxing has been an offence under Singapore's Protection from Harassment Act since 1 January 2020, but the law acts after the harm. The same year, a man in Japan found a pop singer's home from her selfies: he spotted a station reflected in her eyes, matched it on Street View, waited there and followed her home ([SCMP](https://www.scmp.com/week-asia/people/article/3052704/japanese-sex-pest-jailed-stalking-pop-idol-ena-matsuoka-using)). It took him patience across many posts. Today a free vision model does the same reasoning in under a minute.

Most people who post a lot (small creators, streamers, anyone with an audience of strangers) check each photo for their face and maybe a house number. Nobody checks what their posts reveal **together**: the same window view twice, a bus stop in one, a uniform crest in another, a parcel label in a third. Each looks harmless; together they point to a street.

Existing tools look at one image at a time, redact, and trust themselves. Many still blur, and blurred text and faces can be recovered ([McPherson et al., 2016](https://arxiv.org/abs/1609.00408)).

## Who it's for

People with an audience they don't know: creators, streamers, anyone whose posts reach thousands of strangers, and people who need to stay unfindable, like someone who moved away from an abusive ex. It's a one-off audit, not something you run on every post.

## What it does

1. **Audit my posts.** Upload 2–20 recent posts. A cross-post attacker reads them all at once, in posting order, trying to work out where you live. You see how specific its guess gets as the posts add up ("after 3 posts: city … after 12: street") and which posts are **keystones**, the ones without which the guess falls apart.
2. **Fix and re-attack.** Doxx-check pixelates the clues in the keystone posts, then attacks the whole set again. It repeats until the attacker can no longer find your street or building, only your general area (in Singapore, an estate of tens of thousands of homes), then gives you clean copies with all metadata (GPS, device, time) removed.
3. **Check one photo.** The same idea on a single image, with a detector, an attacker and a local face model, plus an attack-verify loop that pixelates harder wherever the attacker can still read something.

## Designed not to help stalkers

The attacker's actual guess **never leaves the server**. You see how specific it is and which posts and clues caused it, never the location itself. The person auditing already knows where they live; someone uploading a stranger's photos learns nothing about where that stranger lives.

## Results

Measured with `eval/run_audit_eval.py` on two Singapore personas built from Wikimedia Commons photos (one resident's feed in Toa Payoh Central, 12 posts; an estate in Dover, 6 posts). A separate judge call checks whether each home guess was actually **correct** against the true address, not how confident the attacker sounded.

| Persona | Best single post | All posts together | After Doxx-check | Posts edited |
|---|---|---|---|---|
| Dover (6 posts) | neighbourhood | **exact building** | city | 1 |
| Toa Payoh (12 posts) | exact building | **exact building** | neighbourhood | 1 |

- **Posts leak more together than alone.** In Dover, no single post got the attacker past the neighbourhood, but the six together gave it the right building.
- **One post usually does the damage.** In Toa Payoh, the guess stayed at "Toa Payoh" for nine posts and jumped to the exact block with the keystone post. Editing that one post took it back to the estate.
- **The attacker overclaims.** It often said "exact address, 95% sure" when only the neighbourhood was right, which is why the eval scores correctness rather than confidence.

Caveat: Google's stronger models were overloaded on the free tier while we tested, so most answers came from Gemini 3.5 Flash-Lite. A weaker attacker means the "before" numbers are a lower bound on what a stranger could find, and the "after" numbers are verified against that attacker only. Two personas is a small sample.

## How it works

```
posts 1..N ─> cross-post attacker (one multi-image call) ─> per-post clues + keystones + how specific
                │  repeated on posts 1..k to show the guess narrowing over time
                ▼
        pixelate keystone clues (size-relative blocks, never blur)
                ▼
        attack the whole set again ──> still finds you? escalate / next keystone ──┐
                ▲                                                                   │
                └───────────────────────────────────────────────────────────────────┘
                          no more specific than your estate? → verified, download clean copies
```

**Smallest edit first.** For a large flagged region, the first fix hides only the readable text inside it (signs, block numbers, labels), found with a small offline text detector. On a test photo of the Toa Payoh Mall arch this changed 2.6% of the photo instead of 49%. The re-attack checks whether that was enough; only if the attacker still uses the region does Doxx-check pixelate all of it, and then harder: 6 → 4 → 3 blocks across, then solid fill. Block size scales with each region, because a fixed size protects a small clue and leaks a large one.

## Run it

You need Python 3.10+ and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
pip install -r requirements.txt
python scripts/get_models.py          # local face + text detectors (recommended; ~2.6 MB)
cp .env.example .env                  # paste your key into .env (Windows: copy .env.example .env)
python app.py                         # open http://localhost:8000
```

If you get a "model not found" error, set `GEMINI_MODEL` in `.env` to a Flash model listed in AI Studio. Responses are cached in `.cache/` by image hash, so re-running the same photos is instant. Photos are held in memory for 30 minutes and never written to disk.

### Eval

- **Profile audit (main):** `python eval/run_audit_eval.py --personas eval/personas`
- **Single-photo detection and blur vs pixelation:** `python eval/run_eval.py --photos eval/photos --labels eval/photos/labels.json`

See [`eval/README.md`](eval/README.md) for how to build the test sets.

### Tests

`pip install pytest && python -m pytest -q`. They use a fake model, so they need no key or network.

## Limitations

- It checks against an **AI attacker**, not every human. A skilled GeoGuessr player with unlimited time can read road markings, plants and sun angle. Doxx-check raises the cost of the cheap, fast, automated attack, which is the one that scales.
- The attacker and the fixer use the same model family, so they can share blind spots. A stronger or different attacker model would make verification stronger.
- Model boxes can be loose, and small clues (a reflection in glasses) are sometimes missed.
- "Verified" means the attacker can't find your street or building. Your estate or neighbourhood may still be visible; hiding that usually means deleting posts, and the app says so.
- The verdict uses how specific the attacker *says* it is. The eval checks whether it is actually right: in testing, the attacker often claimed an exact address when it was only right about the neighbourhood.
- Photos are sent to the Gemini API for analysis. An on-device version is future work.

## Built with

FastAPI, OpenCV, Pillow, NumPy, the Gemini API, [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) (OpenCV Zoo, MIT) and the [PP-OCRv3 text detector](https://github.com/opencv/opencv_zoo/tree/main/models/text_detection_ppocr) (PaddleOCR via OpenCV Zoo, Apache 2.0). Fonts: Archivo (OFL) and Permanent Marker (Apache 2.0), bundled locally. The region and pixelation code is adapted from the author's own earlier privacy-pipeline code (MIT). Everything else was written during the hackathon.

## License

MIT
