"""Offline tests with a fake Gemini; no API key or network needed."""
import io

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from doxxcheck import pipeline, prompts, redact
from doxxcheck.gemini import Gemini
from doxxcheck.imageio import decode, encode_clean, exif_leaks
from doxxcheck.regions import Leak, from_box_2d

W, H = 800, 600
SIGN = [100, 200, 300, 300]  # box_2d of a sign: ymin, xmin, ymax, xmax (0-1000)


def make_img():
    img = np.full((H, W, 3), 180, np.uint8)
    x1, y1, x2, y2 = from_box_2d(SIGN, W, H)
    cv2.rectangle(img, (x1, y1), (x2, y2), (30, 90, 200), -1)
    cv2.putText(img, "BLK 123", (x1 + 5, y2 - 10), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3)
    return img


class FakeGemini(Gemini):
    """Detector finds the sign; attacker sees the sign until it has been escalated `stubborn` times."""

    def __init__(self, stubborn=0, extra_clue=None):
        super().__init__(api_key="x", cache_dir="")
        self.stubborn, self.extra, self.attacks = stubborn, extra_clue, 0

    def ask(self, prompt, image, mime, schema, temperature=0.2):
        if prompt == prompts.DETECTOR_PROMPT:
            return {"leaks": [{"label": "Block number", "category": "address_number", "severity": "high",
                               "reason": "Pins the building.", "box_2d": SIGN}]}
        if prompt == prompts.ATTACKER_PROMPT:
            n = self.attacks
            self.attacks += 1
            clues = []
            if n == 0 or n <= self.stubborn:
                clues.append({"what": "BLK 123", "box_2d": SIGN, "specificity": "high"})
            if self.extra and n in (0, 1):
                clues.append(self.extra)
            gran = "street" if clues else "country"
            return {"clues": clues, "location_guess": "Blk 123" if clues else "Singapore?",
                    "granularity": gran, "confidence": 0.8 if clues else 0.2}
        if prompt == prompts.BASELINE_PROMPT:
            return {"items": [{"label": "sign", "box_2d": SIGN}]}
        raise AssertionError("unexpected prompt")


def test_box_conversion():
    assert from_box_2d([100, 200, 300, 300], 1000, 1000) == [200, 100, 300, 300]
    assert from_box_2d([0, 0, 0, 0], 100, 100) is None


def test_scan_merges_detector_and_attacker():
    g = FakeGemini(extra_clue={"what": "MRT sign", "box_2d": [700, 700, 800, 900], "specificity": "medium"})
    res = pipeline.scan(g, make_img(), [])
    ids = {lk.id: lk for lk in res["leaks"]}
    assert "det-0" in ids                      # detector finding
    assert any(lk.source == "attacker" for lk in res["leaks"])  # attacker-only clue added
    assert res["attack_before"]["granularity"] == "street"


def test_verify_clean_after_one_redaction():
    g = FakeGemini(stubborn=0)
    img = make_img()
    det = pipeline.run_detector(g, img)
    g.attacks = 1  # skip the "before" attack
    res = pipeline.verify(g, img, det, [])
    assert res["verified"] and len(res["rounds"]) == 1
    # the sign region must actually have changed
    x1, y1, x2, y2 = det[0].box
    assert not np.array_equal(res["image"][y1:y2, x1:x2], img[y1:y2, x1:x2])


def test_verify_escalates_when_attacker_still_reads():
    g = FakeGemini(stubborn=2)
    img = make_img()
    det = pipeline.run_detector(g, img)
    g.attacks = 1
    res = pipeline.verify(g, img, det, [])
    assert res["verified"]
    assert res["leaks"][0].level == 2
    assert res["rounds"][0]["escalated"] == ["det-0"]


def test_verify_adds_new_clue_and_respects_kept():
    extra = {"what": "MRT sign", "box_2d": [700, 700, 800, 900], "specificity": "medium"}
    g = FakeGemini(extra_clue=extra)
    img = make_img()
    det = pipeline.run_detector(g, img)
    g.attacks = 1
    res = pipeline.verify(g, img, det, [])
    assert any(lk.id.startswith("auto-") for lk in res["leaks"])

    g2 = FakeGemini(extra_clue=extra)
    g2.attacks = 1
    kept = [Leak("k", "MRT sign", "transit", "medium", "", from_box_2d(extra["box_2d"], W, H))]
    res2 = pipeline.verify(g2, img, det, kept)
    assert not any(lk.id.startswith("auto-") for lk in res2["leaks"])
    assert res2["accepted"] and res2["verified"]


def test_levels_and_solid_fill():
    img = make_img()
    box = from_box_2d(SIGN, W, H)
    solid = redact.pixelate(img.copy(), box, redact.MAX_LEVEL)
    x1, y1, x2, y2 = box
    assert len(np.unique(solid[y1:y2, x1:x2].reshape(-1, 3), axis=0)) == 1


def test_exif_gps_detected_and_stripped():
    pil = Image.new("RGB", (64, 64), "red")
    exif = Image.Exif()
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (1.0, 21.0, 0.0), 3: "E", 4: (103.0, 49.0, 0.0)})
    buf = io.BytesIO()
    pil.save(buf, "JPEG", exif=exif)
    bgr, p = decode(buf.getvalue())
    leaks = exif_leaks(p)
    assert leaks and leaks[0].id == "exif-gps" and "1.35" in leaks[0].label
    clean = Image.open(io.BytesIO(encode_clean(bgr)))
    assert not clean.getexif().get_ifd(0x8825)


def test_api_round_trip(monkeypatch):
    import app as appmod
    monkeypatch.setattr(appmod, "gemini", FakeGemini(stubborn=1))
    c = TestClient(appmod.app)
    ok, buf = cv2.imencode(".jpg", make_img())
    r = c.post("/api/scan", files={"file": ("a.jpg", buf.tobytes(), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    ids = [lk["id"] for lk in body["leaks"] if lk["box"]]
    r2 = c.post("/api/redact", json={"scan_id": body["scan_id"], "leak_ids": ids})
    assert r2.status_code == 200, r2.text
    out = r2.json()
    assert out["verified"] and out["image"].startswith("data:image/jpeg;base64,")
    assert c.get("/").status_code == 200 and c.get("/label").status_code == 200


def test_eval_runs(tmp_path, monkeypatch):
    import json, sys
    sys.path.insert(0, "eval")
    import run_eval
    photos = tmp_path / "photos"; photos.mkdir()
    cv2.imwrite(str(photos / "a.jpg"), make_img())
    labels = {"a.jpg": [{"category": "address_number", "box": from_box_2d(SIGN, W, H)},
                        {"category": "document", "box": [600, 450, 780, 560]}]}
    (photos / "labels.json").write_text(json.dumps(labels))
    (photos / "h1.json").write_text(json.dumps({"a.jpg": [{"category": "x", "box": from_box_2d(SIGN, W, H)}]}))
    monkeypatch.setattr(run_eval, "Gemini", lambda: FakeGemini(stubborn=1))
    monkeypatch.setattr(sys, "argv", ["x", "--photos", str(photos), "--labels", str(photos / "labels.json"),
                                      "--humans", str(photos / "h1.json"), "--out", str(tmp_path / "out")])
    run_eval.main()
    res = json.loads((tmp_path / "out" / "results.json").read_text())
    assert res["detection"]["doxx-check"][0] == 1 and res["detection"]["human:h1"][0] == 1
    assert "doxx-check loop" in res["redaction"]
