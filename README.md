# Doxx-check

**Blurring a photo doesn't hide what's in it. Doxx-check finds what in a photo gives away where you are, pixelates it properly, then attacks its own output and only calls the photo safe when the attacker comes up empty.**

Built for [SLAY HACKS 2026](https://slayy-hacks.devpost.com).

## The problem

People check a photo for their face and maybe their house number before posting. They miss the rest: a block number on a void deck pillar, a parcel label on the table, a uniform crest, a bus route board, a reflection in sunglasses, and the GPS coordinates stored in the file. Investigators and stalkers read these clues for a living, and today a vision model reads them for free.

The usual fix makes it worse. Blur feels safe, but blurred text and faces can be recovered or re-identified ([McPherson et al., 2016](https://arxiv.org/abs/1609.00408)), and our own experiments agree. Existing tools redact and then trust themselves. Nothing checks whether the redaction actually worked.

## How it works

```
photo ─┬─> vision model: "what gives this person away?" ──┐
       ├─> attacker model: "locate and identify them"  ───┼─> leaks (you choose what to keep)
       ├─> local face model (YuNet)                    ───┤
       └─> file metadata (GPS, device, time)           ───┘
                                                           │
      ┌──────────── redact: size-relative pixelation <────┘
      │                         ▲
      └─> attacker re-runs ─────┤ still reads it? pixelate that region harder (6 → 4 → 3 cells → solid)
                                │ new clue?      hide it too
                                └ nothing left?  verified, download
```

- **Two models, two jobs.** A detector lists leaks with reasons. A separate attacker prompt plays an OSINT investigator and tries to locate the person. Anything the attacker uses that the detector missed is added.
- **Size-relative pixelation, not blur.** A fixed block size protects a small face and leaks a big one, so the block size is set by how many cells span each region. Escalation reduces the cells until the attacker gives up.
- **Verified, not assumed.** After redaction the attacker runs again on the output. The photo is only marked verified when it finds nothing outside areas you chose to keep.
- **Metadata always stripped.** The output is re-encoded from pixels, so GPS, device and time never survive.

## Results

Measured on our own labelled photo set with `eval/run_eval.py`. Numbers go here once the eval has run on the real photo set; see `eval/results/results.md`.

## Run it

You need Python 3.10+ and a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
pip install -r requirements.txt
python scripts/get_models.py          # optional: YuNet face model for the local face pass
cp .env.example .env                  # then paste your key into .env
python app.py                         # open http://localhost:8000
```

On Windows use `copy .env.example .env`. If you get a "model not found" error, set `GEMINI_MODEL` in `.env` to a Flash model listed in AI Studio.

Responses are cached in `.cache/` by image hash, so a second run on the same photo is instant (handy for demos). Photos themselves are only held in memory for 30 minutes and never written to disk.

### Eval

```bash
python app.py                         # then open http://localhost:8000/label
# label each photo's leaks, export labels.json into eval/photos/
python eval/run_eval.py --photos eval/photos --labels eval/photos/labels.json
```

See [`eval/README.md`](eval/README.md) for how the photo set is built and what is measured.

### Tests

```bash
pip install pytest && python -m pytest -q
```

The tests use a fake model, so they need no key or network.

## Limitations

- Model boxes can be loose, and very small leaks (a reflection in glasses) are sometimes missed.
- The attacker and detector come from the same model family, so they can share blind spots. A stronger, different attacker model would make verification stronger.
- Landmarks and skylines are often the point of the photo, so they're kept by default and reported as accepted risk rather than hidden.
- Images go to the Gemini API for analysis. An on-device version is future work.

## Built with

FastAPI, OpenCV, Pillow, NumPy, the Gemini API, and [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) (OpenCV Zoo, MIT). The region and pixelation code is adapted from the author's own earlier privacy-pipeline code (MIT). Everything else was written during the hackathon.

## License

MIT
