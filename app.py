"""FastAPI server: /api/scan, /api/redact, plus the static UI and the labelling page."""
from __future__ import annotations

import base64
import os
import time
import uuid
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from doxxcheck import audit, pipeline  # noqa: E402
from doxxcheck.env import load_env
from doxxcheck.gemini import Gemini, GeminiError
from doxxcheck.imageio import decode, encode_clean, exif_leaks
from doxxcheck.regions import Leak

ROOT = Path(__file__).parent

load_env(ROOT / ".env")
MAX_BYTES = 15 * 1024 * 1024
TTL = 30 * 60

app = FastAPI(title="Doxx-check")
gemini = Gemini()
AUDITS: dict = {}  # audit_id -> {"bgrs", "final", "t"}
SCANS: dict = {}  # scan_id -> {"bgr", "leaks", "t"}; in memory, photos are never written to disk


def _gc():
    now = time.time()
    for store in (SCANS, AUDITS):
        for k in [k for k, v in store.items() if now - v["t"] > TTL]:
            store.pop(k, None)


def _hide(att: dict) -> dict:
    """Never send the attacker's location guess to the browser (see doxxcheck/audit.py)."""
    return {k: v for k, v in att.items() if k not in ("location_guess", "guess")}


def _data_url(bgr) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(encode_clean(bgr, quality=88)).decode()


@app.exception_handler(Exception)
async def _any_err(_, exc: Exception):
    import traceback
    traceback.print_exc()  # full detail in the terminal
    return JSONResponse({"error": f"{exc.__class__.__name__}: {exc}"}, status_code=500)


@app.exception_handler(GeminiError)
async def _gem_err(_, exc: GeminiError):
    return JSONResponse({"error": str(exc)}, status_code=502)


@app.post("/api/scan")
async def scan(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Image too large (15 MB max)")
    try:
        bgr, pil = decode(data)
    except Exception:
        raise HTTPException(400, "Could not read that image")
    res = pipeline.scan(gemini, bgr, exif_leaks(pil))
    _gc()
    sid = uuid.uuid4().hex
    SCANS[sid] = {"bgr": bgr, "leaks": res["leaks"], "t": time.time()}
    return {"scan_id": sid, "width": res["width"], "height": res["height"],
            "leaks": [lk.to_dict() for lk in res["leaks"]], "attack_before": _hide(res["attack_before"])}


class RedactReq(BaseModel):
    scan_id: str
    leak_ids: List[str]


@app.post("/api/redact")
def redact(req: RedactReq):
    s = SCANS.get(req.scan_id)
    if not s:
        raise HTTPException(404, "Scan expired, upload the photo again")
    chosen = set(req.leak_ids)
    selected: List[Leak] = [lk for lk in s["leaks"] if lk.id in chosen]
    kept: List[Leak] = [lk for lk in s["leaks"] if lk.id not in chosen]
    res = pipeline.verify(gemini, s["bgr"], selected, kept)
    jpg = encode_clean(res["image"])
    return {
        "image": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(),
        "verified": res["verified"],
        "rounds": [_hide(r) for r in res["rounds"]],
        "residual": res["residual"],
        "accepted": res["accepted"],
        "leaks": [lk.to_dict() for lk in res["leaks"]],
        "metadata_stripped": True,
        "hidden_fraction": res["hidden_fraction"],
    }


MAX_POSTS = 20


@app.post("/api/audit")
async def audit_posts(files: List[UploadFile] = File(...)):
    if not 2 <= len(files) <= MAX_POSTS:
        raise HTTPException(400, f"Upload between 2 and {MAX_POSTS} posts, oldest first")
    bgrs, photos = [], []
    for i, f in enumerate(files):
        data = await f.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"{f.filename} is too large (15 MB max)")
        try:
            bgr, pil = decode(data)
        except Exception:
            raise HTTPException(400, f"Could not read {f.filename}")
        gps = any(lk.id == "exif-gps" for lk in exif_leaks(pil))
        bgrs.append(bgr)
        photos.append({"index": i, "name": f.filename, "gps": gps, "width": bgr.shape[1], "height": bgr.shape[0]})
    res = audit.audit(gemini, bgrs)
    _gc()
    aid = uuid.uuid4().hex
    AUDITS[aid] = {"bgrs": bgrs, "final": res["final"], "t": time.time()}
    for p, fp in zip(photos, res["final"]["photos"]):
        p.update(importance=fp["importance"], clues=fp["clues"])
    return {"audit_id": aid, "checkpoints": [_hide(c) for c in res["checkpoints"]], "photos": photos,
            "final": _hide({k: res["final"][k] for k in ("granularity", "confidence", "guess")}),
            "gps_count": sum(p["gps"] for p in photos)}


class FixReq(BaseModel):
    audit_id: str


@app.post("/api/audit/fix")
def audit_fix(req: FixReq):
    a = AUDITS.get(req.audit_id)
    if not a:
        raise HTTPException(404, "Audit expired, upload the posts again")
    res = audit.fix(gemini, a["bgrs"], a["final"])
    changed = {i for i, lks in res["leaks"].items() if lks}
    return {
        "verified": res["verified"],
        "rounds": res["rounds"],
        "after": _hide({k: res["after"][k] for k in ("granularity", "confidence", "guess")}),
        "delete_suggested": res["delete_suggested"],
        "after_photos": [{"importance": p["importance"], "clues": p["clues"]} for p in res["after"]["photos"]],
        "photos": [{"index": i, "changed": i in changed, "image": _data_url(img)} for i, img in enumerate(res["images"])],
    }


@app.get("/api/health")
def health():
    import time as _t
    busy = {m: round(t - _t.time()) for m, t in gemini._busy_until.items() if t > _t.time()}
    return {"ok": True, "model": gemini.model, "fallbacks": gemini.models[1:], "key_set": bool(gemini.api_key),
            "last_model_used": gemini.last_model, "skipping_for_seconds": busy}


@app.get("/api/models")
def models():
    return {"models": gemini.list_models()}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/label")
def label_page():
    return FileResponse(ROOT / "static" / "label.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

if __name__ == "__main__":
    import uvicorn
    host = os.environ.get("HOST", "127.0.0.1")  # local only by default; Docker sets 0.0.0.0 itself
    print(f"Open http://localhost:{os.environ.get('PORT', 8000)} in your browser")
    uvicorn.run("app:app", host=host, port=int(os.environ.get("PORT", 8000)))
