# Devpost submission draft

Paste each section into the matching Devpost field. Replace the bracketed links before submitting.

---

## Project name

Doxx-check

## Tagline (short description)

No single post gives your home away. A dozen together often do. Doxx-check attacks your posts like a stalker would, finds the one that gives you away, fixes it, and attacks again to prove it worked.

## Inspiration

In 2019, CNA's *Why It Matters* took a Singapore radio DJ's public social media posts and, from those alone, worked out his running route, the street he lives on and the layout of his home. Doxxing has been a crime under Singapore's Protection from Harassment Act since 2020, but the law only acts after the harm is done.

It can go further. In 2019 a man in Japan found a pop singer's home from her selfies. He spotted a train station reflected in her eyes, matched it on Street View, waited there and followed her home. It took him weeks of going through her posts.

Today a free vision model does the same reasoning in under a minute. People check each photo for their face or house number before posting, but nobody checks what their posts reveal **together**: a block number in one, the estate's mall in another, a bus stop in a third. Each looks harmless. Together they point to a building.

## What it does

- **Audit my posts.** Upload 2–20 recent posts. An AI attacker reads them all at once, in posting order, and tries to work out where you live. You see how specific its guess gets as the posts add up, and which posts are **keystones**: the ones without which the guess falls apart.
- **Fix and re-attack.** Doxx-check pixelates the clues in the keystone posts, then attacks the whole set again, repeating until the attacker can no longer find your street or building. You download clean copies with GPS and other metadata removed.
- **Check one photo.** The same idea for a single image, with an extra local face model and a verify loop that pixelates harder wherever the attacker can still read something.

**Designed not to help stalkers.** The attacker's actual guess never leaves the server. You see how specific it got and which clues caused it, never the location itself. You already know where you live; someone uploading a stranger's photos learns nothing.

## How we built it

- **Back end:** Python and FastAPI. **Front end:** plain HTML and JavaScript.
- **AI:** the Gemini API, with structured JSON output and bounding boxes. Three separate roles:
  - a **detector** that lists what in a photo gives you away, with reasons
  - an **attacker** that reads all your posts together, rates each one keystone / supporting / none, and estimates how precisely it can place your home
  - a **judge**, used only in the evaluation, that checks whether a guess was actually right
- **Smallest edit first:** for a large flagged region, the first fix hides only the readable text inside it (signs, block numbers), found with an offline text detector (PP-OCRv3). On our Toa Payoh Mall photo that changed 2.6% of the photo instead of 49%. Only if the re-attack still finds you does it pixelate the whole region.
- **Redaction:** size-relative pixelation (6 → 4 → 3 blocks across, then solid fill), never blur. Blurred text and faces can be recovered. A fixed block size protects a small clue and leaks a big one, so the block size scales with each region.
- **The verify loop** is the core idea. Existing tools redact and trust themselves. Doxx-check re-runs the attacker on its own output and only calls the result verified when the attacker fails.
- **Reliability:** the free tier was often overloaded, so the app falls back through a chain of Gemini models and skips busy ones for a few minutes.
- **Reused open-source components:** YuNet (OpenCV Zoo, MIT) for the local face pass, PP-OCRv3 (PaddleOCR via OpenCV Zoo, Apache 2.0) for text detection, Archivo and Permanent Marker fonts, and region and pixelation code adapted from the author's own earlier privacy-pipeline code (MIT). Everything else was written during the hackathon.

## Results

We built two Singapore test feeds from Wikimedia Commons photos with known locations, and scored whether the attacker's home guess was actually **correct**, not how confident it sounded.

| Feed | Best single post | All posts together | After Doxx-check | Posts edited |
|---|---|---|---|---|
| Dover (6 posts) | neighbourhood | exact building | city | 1 |
| Toa Payoh (12 posts) | exact building | exact building | neighbourhood | 1 |

- In Dover, no single post got the attacker past the neighbourhood. All six together gave it the right building.
- In Toa Payoh, the attacker knew only the estate for nine posts. One photo outside the block took it to the exact building, and editing that one post took it back to the estate.
- The attacker often claimed "exact address, 95% sure" when only the neighbourhood was right. That's why we score correctness, not confidence.

## Challenges we ran into

- **The free tier was overloaded** for days. We built a model fallback chain, a cool-down for busy models, and a cache that records which model gave each answer, so a weaker model's result never silently stands in for a stronger one's.
- **Fixes that ruined the photo.** Pixelating a whole flagged region often wiped out half the picture, so a "safe" photo nobody would post. Starting with a text-only edit and escalating only when the attacker proves it necessary cut the edited area from 49% to 2.6% on our test photo.
- **A first version "won" by destroying photos.** When a neon sign filled the whole frame, pixelating it made the attacker fail. Now any region covering more than about a third of the photo is flagged as "the scene itself gives this away", never auto-hidden, and the result shows how much of the photo was changed.
- **Prompt framing mattered.** Framing the attacker as the user checking their own photos, rather than as a hostile investigator, made the models cooperate reliably, and it describes what the tool actually does.

## Accomplishments that we're proud of

- An attacker that verifies its own fixes, instead of a redaction tool that trusts itself.
- An evaluation that checks whether guesses are right, which caught the model overclaiming.
- A design where the dangerous output, the location guess, never reaches the user's screen.

## What we learned

One post usually does the damage, so you don't need to delete your feed, just find that post. Model confidence is a poor guide to whether a model is right.

## What's next for Doxx-check

- A stronger, separate attacker model for verification, since the detector and attacker currently share blind spots.
- On-device processing so photos never leave the phone.
- A "before you post" mode that checks a new photo against what your existing posts already reveal.

## Limitations (stated honestly)

- **It checks against an AI attacker, not every human.** A skilled GeoGuessr player with unlimited time can still read road markings and plants. Doxx-check raises the cost of the cheap, fast, automated attack, the one that scales.
- **"Verified" means the attacker can't find your street or building.** Your estate may still be visible; hiding that usually means deleting posts, and the app says so.
- **Most evaluation answers came from Gemini 3.5 Flash-Lite,** because the stronger models were overloaded on the free tier. Two test feeds is a small sample.
- **The test feeds are street photos.** They don't include the "at home, near a window" shots the tool is also meant to catch.

## Built with

python, fastapi, gemini-api, opencv, pillow, numpy, javascript, html, css

## Links

- Repo: https://github.com/Zhanrock/doxx-check (make it public before submitting)
- Demo video: [YouTube link]
- Photo credits: the test photos are from Wikimedia Commons under CC BY-SA. Credits are in `eval/personas/*/ATTRIBUTION.md` (the Toa Payoh set is by LN9267).

## Screenshots to upload

1. The audit result: red verdict, timeline, keystone card.
2. After the fix: green verdict and the fixed post.
3. The single-photo check with boxes on the leaks.
4. The results table.
