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
        if prompt == prompts.CROSS_PROMPT:
            n = len(image)
            self.cross = getattr(self, "cross", 0) + 1
            fixed = self.cross > getattr(self, "cross_until_fixed", 99)
            photos = [{"photo": i + 1, "importance": "none", "clues": []} for i in range(n)]
            if n >= 2 and not fixed:
                photos[1] = {"photo": 2, "importance": "keystone",
                             "clues": [{"what": "BLK 123 seen from window", "box_2d": SIGN, "specificity": "high"}]}
            gran = "city" if fixed or n < 2 else "street"
            return {"photos": photos, "home_guess": "SECRET-GUESS Blk 123", "granularity": gran, "confidence": 0.7}
        if prompt.startswith(prompts.JUDGE_PROMPT[:30]):
            return {"correct_level": "street" if "Blk 123" in prompt else "city", "why": "test"}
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


def test_audit_and_fix_loop():
    from doxxcheck import audit
    g = FakeGemini()
    imgs = [make_img() for _ in range(4)]
    res = audit.audit(g, imgs)
    assert [c["k"] for c in res["checkpoints"]] == [1, 2, 3, 4]
    assert res["checkpoints"][0]["granularity"] == "city" and res["final"]["granularity"] == "street"
    assert res["final"]["photos"][1]["importance"] == "keystone"
    g.cross_until_fixed = g.cross  # the next attack sees the fixed set
    fx = audit.fix(g, imgs, res["final"])
    assert fx["verified"] and fx["rounds"][0]["fixed_photos"] == [1]
    assert not np.array_equal(fx["images"][1], imgs[1]) and np.array_equal(fx["images"][0], imgs[0])


def test_audit_api_never_leaks_guess(monkeypatch):
    import app as appmod
    g = FakeGemini()
    monkeypatch.setattr(appmod, "gemini", g)
    c = TestClient(appmod.app)
    ok, buf = cv2.imencode(".jpg", make_img())
    files = [("files", (f"{i}.jpg", buf.tobytes(), "image/jpeg")) for i in range(3)]
    r = c.post("/api/audit", files=files)
    assert r.status_code == 200, r.text
    assert "SECRET-GUESS" not in r.text and r.json()["final"]["granularity"] == "street"
    g.cross_until_fixed = g.cross
    r2 = c.post("/api/audit/fix", json={"audit_id": r.json()["audit_id"]})
    assert r2.status_code == 200 and "SECRET-GUESS" not in r2.text
    assert r2.json()["verified"] and r2.json()["photos"][1]["changed"]
    # single-photo flow hides the guess too
    r3 = c.post("/api/scan", files={"file": ("a.jpg", buf.tobytes(), "image/jpeg")})
    assert "location_guess" not in r3.text
    assert c.post("/api/audit", files=files[:1]).status_code == 400


def test_audit_eval_runs(tmp_path, monkeypatch):
    import json, sys
    sys.path.insert(0, "eval")
    import run_audit_eval
    d = tmp_path / "personas" / "p1"; d.mkdir(parents=True)
    for i in range(3):
        cv2.imwrite(str(d / f"{i:02d}.jpg"), make_img())
    (d / "truth.json").write_text(json.dumps({"home": "Blk 123 Jurong West"}))
    g = FakeGemini(); g.cross_until_fixed = 3 + 3  # 3 single-post calls + 3 checkpoints
    monkeypatch.setattr(run_audit_eval, "Gemini", lambda: g)
    monkeypatch.setattr(sys, "argv", ["x", "--personas", str(tmp_path / "personas"), "--out", str(tmp_path / "o")])
    run_audit_eval.main()
    row = json.loads((tmp_path / "o" / "audit_results.json").read_text())["rows"][0]
    assert row["together_correct"] == "street" and row["after_fix_claimed"] == "city" and row["posts_edited"] == 1


def test_timeout_returns_readable_json(monkeypatch):
    import httpx
    import app as appmod
    from doxxcheck import gemini as gm

    def boom(*a, **k):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(gm.httpx, "post", boom)
    monkeypatch.setattr(appmod, "gemini", gm.Gemini(api_key="k", cache_dir="", timeout=5))
    c = TestClient(appmod.app, raise_server_exceptions=False)
    ok, buf = cv2.imencode(".jpg", make_img())
    r = c.post("/api/scan", files={"file": ("a.jpg", buf.tobytes(), "image/jpeg")})
    assert r.status_code == 502 and "timed out after 5s" in r.json()["error"]


def test_unexpected_error_is_json(monkeypatch):
    import app as appmod
    def bad(*a, **k):
        raise ValueError("kaboom")
    monkeypatch.setattr(appmod.pipeline, "scan", bad)
    c = TestClient(appmod.app, raise_server_exceptions=False)
    ok, buf = cv2.imencode(".jpg", make_img())
    r = c.post("/api/scan", files={"file": ("a.jpg", buf.tobytes(), "image/jpeg")})
    assert r.status_code == 500 and "kaboom" in r.json()["error"]


def test_busy_model_is_skipped_for_a_while(monkeypatch):
    import httpx
    from doxxcheck import gemini as gm
    monkeypatch.setattr(gm.time, "sleep", lambda s: None)
    seen = []
    def fake(url, json=None, timeout=None, headers=None):
        m = url.split("/models/")[1].split(":")[0]
        seen.append(m)
        if m == "big":
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]})
    monkeypatch.setattr(gm.httpx, "post", fake)
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "small")
    g = gm.Gemini(api_key="k", model="big", cache_dir="")
    assert g.ask("a", b"x", "image/jpeg", {}) == {"ok": 1} and g.last_model == "small"
    seen.clear()
    g.ask("b", b"y", "image/jpeg", {})
    assert seen == ["small"]  # "big" is cooling down, not retried


class SceneGemini(FakeGemini):
    """The detector and attacker both point at (almost) the whole photo, like a neon facade."""
    WHOLE = [20, 20, 980, 980]

    def ask(self, prompt, image, mime, schema, temperature=0.2):
        if prompt == prompts.DETECTOR_PROMPT:
            return {"leaks": [{"label": "Neon facade", "category": "logo_or_uniform", "severity": "high",
                               "reason": "Famous bar front.", "box_2d": self.WHOLE},
                              {"label": "Block number", "category": "address_number", "severity": "high",
                               "reason": "Pins the building.", "box_2d": SIGN}]}
        if prompt == prompts.ATTACKER_PROMPT:
            return {"clues": [{"what": "famous bar facade", "box_2d": self.WHOLE, "specificity": "high"}],
                    "location_guess": "x", "granularity": "street", "confidence": 0.8}
        if prompt == prompts.CROSS_PROMPT:
            n = len(image)
            photos = [{"photo": i + 1, "importance": "none", "clues": []} for i in range(n)]
            photos[0] = {"photo": 1, "importance": "keystone",
                         "clues": [{"what": "famous bar facade", "box_2d": self.WHOLE, "specificity": "high"}]}
            return {"photos": photos, "home_guess": "x", "granularity": "street", "confidence": 0.8}
        return super().ask(prompt, image, mime, schema, temperature)


def test_whole_scene_is_flagged_not_destroyed():
    from doxxcheck import audit
    g = SceneGemini()
    img = make_img()
    res = pipeline.scan(g, img, [])
    scene = [lk for lk in res["leaks"] if lk.category == "scene"]
    assert len(scene) == 1 and "don't post this photo" in scene[0].reason
    # even if the user selects everything, the scene clue is reported, never escalated or auto-added
    sel = [lk for lk in res["leaks"] if lk.box]
    v = pipeline.verify(g, img, sel, [])
    assert not any(lk.id.startswith("auto-") for lk in v["leaks"]) and v["accepted"]
    assert 0 < v["hidden_fraction"] <= 1
    # selecting only the small leak keeps most of the photo intact
    small = [lk for lk in res["leaks"] if lk.box and lk.category != "scene"]
    assert pipeline.verify(g, img, small, [])["hidden_fraction"] < 0.1
    # the audit suggests deleting a keystone whose giveaway is the whole scene
    fx = audit.fix(g, [img, img], audit.run_cross(g, [img, img]))
    assert fx["delete_suggested"] == [0] and not fx["leaks"][0]   # no text model: nothing to edit, suggest deleting


def test_whole_scene_tries_text_only_first(monkeypatch):
    from doxxcheck import audit, redact
    monkeypatch.setattr(redact, "text_available", lambda: True)
    monkeypatch.setattr(redact, "text_boxes_in", lambda im, box: [[100, 100, 260, 140]])
    g = SceneGemini()
    img = make_img()
    fx = audit.fix(g, [img, img], audit.run_cross(g, [img, img]))
    lk = fx["leaks"][0][0]
    assert lk.category == "scene" and lk.level == redact.TEXT_ONLY   # hid only the text, never escalated
    assert fx["delete_suggested"] == [0]                             # attacker still recognised the scene


def test_fetch_persona_build_and_candidates(tmp_path, monkeypatch):
    import json, sys
    sys.path.insert(0, "scripts")
    import fetch_persona as fp
    ok, buf = cv2.imencode(".jpg", make_img())

    def page(title, n):
        return {"title": title, "imageinfo": [{
            "thumburl": f"https://upload.example/{n}.jpg", "descriptionurl": f"https://commons.example/{n}",
            "extmetadata": {"ImageDescription": {"value": "<b>HDB block</b>"}, "Artist": {"value": "<a>Someone</a>"},
                            "LicenseShortName": {"value": "CC BY-SA 4.0"}, "LicenseUrl": {"value": "https://cc/4.0"},
                            "GPSLatitude": {"value": "1.33"}, "GPSLongitude": {"value": "103.85"}}}]}

    class FakeClient:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, params=None, **k):
            if "upload.example" in url:
                return httpx.Response(200, content=buf.tobytes())
            if params.get("titles"):
                ts = params["titles"].split("|")
            else:
                ts = ["File:Toa Payoh 14-05-2024(2).jpg", "File:Toa Payoh 14-05-2024(11).jpg", "File:Other.jpg"]
            return httpx.Response(200, json={"query": {"pages": {str(i): page(t, i) for i, t in enumerate(ts)}}},
                                  request=httpx.Request("GET", url))

    import httpx
    monkeypatch.setattr(fp.httpx, "Client", FakeClient)
    monkeypatch.setattr(fp, "ROOT", tmp_path)
    fp.candidates("Category:Toa Payoh", "14-05-2024")
    cdir = tmp_path / "eval/personas/_candidates/toa-payoh-14-05-2024"
    meta = json.loads((cdir / "metadata.json").read_text())
    assert [m["title"] for m in meta] == ["File:Toa Payoh 14-05-2024(2).jpg", "File:Toa Payoh 14-05-2024(11).jpg"]
    assert meta[0]["author"] == "Someone" and meta[0]["gps"] == ["1.33", "103.85"]
    man = tmp_path / "m.json"
    man.write_text(json.dumps({"name": "tp", "home": "Lorong 8 Toa Payoh",
                               "files": ["File:Toa Payoh 14-05-2024(11).jpg", "File:Toa Payoh 14-05-2024(2).jpg"]}))
    fp.build(str(man))
    out = tmp_path / "eval/personas/tp"
    assert json.loads((out / "truth.json").read_text())["order"] == ["01.jpg", "02.jpg"]
    assert "CC BY-SA 4.0" in (out / "ATTRIBUTION.md").read_text() and (out / "02.jpg").exists()


def test_cache_does_not_pass_off_fallback_answers(monkeypatch, tmp_path):
    import httpx
    from doxxcheck import gemini as gm
    monkeypatch.setattr(gm.time, "sleep", lambda s: None)
    busy = {"big": True}
    def fake(url, json=None, timeout=None, headers=None):
        m = url.split("/models/")[1].split(":")[0]
        if m == "big" and busy["big"]:
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"by": "%s"}' % m}]}}]})
    monkeypatch.setattr(gm.httpx, "post", fake)
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "small")
    g = gm.Gemini(api_key="k", model="big", cache_dir=str(tmp_path))
    assert g.ask("p", b"x", "image/jpeg", {}) == {"by": "small"}
    busy["big"] = False
    g2 = gm.Gemini(api_key="k", model="big", cache_dir=str(tmp_path))
    assert g2.ask("p", b"x", "image/jpeg", {}) == {"by": "big"}  # re-asked the main model, not the cached fallback
    assert g2.ask("p", b"x", "image/jpeg", {}) == {"by": "big"} and g2.models_used == {"big": 1, "big (cached)": 1}


def test_busy_chain_waits_then_succeeds(monkeypatch):
    import httpx
    from doxxcheck import gemini as gm
    slept = []
    monkeypatch.setattr(gm.time, "sleep", lambda s: slept.append(s))
    state = {"n": 0}
    def fake(url, json=None, timeout=None, headers=None):
        state["n"] += 1
        if state["n"] <= 2:  # both attempts of the only model busy in the first cycle
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]})
    monkeypatch.setattr(gm.httpx, "post", fake)
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "")
    monkeypatch.setenv("GEMINI_RETRY_CYCLES", "3")
    monkeypatch.setenv("GEMINI_CYCLE_WAIT", "60")
    g = gm.Gemini(api_key="k", model="only", cache_dir="")
    assert g.ask("p", b"x", "image/jpeg", {}) == {"ok": 1} and 60.0 in slept


def test_audit_eval_survives_a_failed_persona(tmp_path, monkeypatch):
    import json, sys
    sys.path.insert(0, "eval")
    import run_audit_eval
    from doxxcheck.gemini import GeminiError
    for name in ("a-bad", "b-good"):
        d = tmp_path / "personas" / name; d.mkdir(parents=True)
        for i in range(2):
            cv2.imwrite(str(d / f"{i:02d}.jpg"), make_img())
        (d / "truth.json").write_text(json.dumps({"home": "Blk 123"}))
    (tmp_path / "personas" / "_candidates").mkdir()

    class Flaky(FakeGemini):
        def ask(self, prompt, image, mime, schema, temperature=0.2):
            if self.fail_next:
                self.fail_next = False  # fail exactly once: the first persona's first call
                raise GeminiError("All models busy or unavailable (x)")
            return super().ask(prompt, image, mime, schema, temperature)
    g = Flaky(); g.fail_next = True
    orig = run_audit_eval.audit.audit
    def audit_hook(gg, bgrs):
        out = orig(gg, bgrs); return out
    monkeypatch.setattr(run_audit_eval, "Gemini", lambda: g)
    real_judged = run_audit_eval.judged
    def judged(gg, truth, guess):
        gg.fail_next = False  # only the first persona's first call fails
        return real_judged(gg, truth, guess)
    monkeypatch.setattr(sys, "argv", ["x", "--personas", str(tmp_path / "personas"), "--out", str(tmp_path / "o"), "--skip-single"])
    run_audit_eval.main()
    rows = json.loads((tmp_path / "o" / "audit_results.json").read_text())["rows"]
    assert rows[0]["persona"] == "a-bad" and "error" in rows[0]
    assert rows[1]["persona"] == "b-good" and "together_correct" in rows[1]
    assert "failed" in (tmp_path / "o" / "audit_results.md").read_text()



def test_neighbourhood_is_the_bar(monkeypatch):
    from doxxcheck import audit
    assert audit.rank("neighbourhood") <= audit.SAFE_RANK < audit.rank("street")
    import app as appmod
    g = FakeGemini()
    monkeypatch.setattr(appmod, "gemini", g)
    c = TestClient(appmod.app)
    ok, buf = cv2.imencode(".jpg", make_img())
    r = c.post("/api/audit", files=[("files", (f"{i}.jpg", buf.tobytes(), "image/jpeg")) for i in range(3)])
    assert "SECRET-GUESS" not in r.text and all("guess" not in cp for cp in r.json()["checkpoints"])


def test_text_only_first_then_escalate(monkeypatch):
    """Regions start by hiding just their text; a small region escalates to whole if the attacker persists."""
    from doxxcheck import redact
    img = make_img()
    small = from_box_2d([100, 100, 350, 350], W, H)   # ~6% of the frame: within the edit budget
    text = [small[0] + 20, small[1] + 20, small[0] + 120, small[1] + 45]
    monkeypatch.setattr(redact, "text_available", lambda: True)
    monkeypatch.setattr(redact, "text_boxes_in", lambda im, box: [text])
    assert redact.start_level(small, W, H) == redact.TEXT_ONLY
    lk = Leak("x", "sign", "street_sign", "high", "", small, level=redact.TEXT_ONLY)
    out, edited = redact.apply_with_boxes(img, [lk])
    assert len(edited) == 1 and edited[0][2] - edited[0][0] < 150    # only the text line changed
    lk.level = 0                                                      # escalation: the whole (small) region
    out2, edited2 = redact.apply_with_boxes(img, [lk])
    assert edited2[0][2] - edited2[0][0] >= small[2] - small[0]


def test_big_region_is_never_pixelated_whole(monkeypatch):
    """Over the edit budget: only text is ever hidden, even after escalation or when no text is found."""
    from doxxcheck import redact
    from doxxcheck.regions import coverage
    img = make_img()
    big = from_box_2d([50, 50, 700, 700], W, H)          # ~40% of the frame
    monkeypatch.setattr(redact, "text_available", lambda: True)
    monkeypatch.setattr(redact, "text_boxes_in", lambda im, box: [])
    for level in (redact.TEXT_ONLY, 0, 2):
        out, edited = redact.apply_with_boxes(img, [Leak("x", "s", "other", "high", "", big, level=level)])
        assert coverage(edited, W, H) == 0 and np.array_equal(out, img)


def test_small_region_without_text_is_pixelated(monkeypatch):
    from doxxcheck import redact
    img = make_img()
    small = from_box_2d([100, 100, 350, 350], W, H)
    monkeypatch.setattr(redact, "text_available", lambda: True)
    monkeypatch.setattr(redact, "text_boxes_in", lambda im, box: [])
    out, edited = redact.apply_with_boxes(img, [Leak("x", "s", "other", "high", "", small, level=redact.TEXT_ONLY)])
    assert edited and edited[0][2] - edited[0][0] >= small[2] - small[0]   # nothing to target, region is small: pixelate it


def test_verify_reports_only_the_area_actually_edited(monkeypatch):
    from doxxcheck import redact
    big = from_box_2d([50, 50, 700, 700], W, H)
    text = [big[0] + 40, big[1] + 40, big[0] + 200, big[1] + 80]
    monkeypatch.setattr(redact, "text_available", lambda: True)
    monkeypatch.setattr(redact, "text_boxes_in", lambda im, box: [text])
    g = FakeGemini(stubborn=0); g.attacks = 1
    res = pipeline.verify(g, make_img(), [Leak("x", "sign", "street_sign", "high", "", big)], [])
    assert res["verified"] and res["hidden_fraction"] < 0.05
