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

from doxxcheck import pipeline  # noqa: E402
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
SCANS: dict = {}  # scan_id -> {"bgr", "leaks", "t"}; in memory, photos are never written to disk


def _gc():
    now = time.time()
    for k in [k for k, v in SCANS.items() if now - v["t"] > TTL]:
        SCANS.pop(k, None)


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
            "leaks": [lk.to_dict() for lk in res["leaks"]], "attack_before": res["attack_before"]}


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
        "rounds": res["rounds"],
        "residual": res["residual"],
        "accepted": res["accepted"],
        "leaks": [lk.to_dict() for lk in res["leaks"]],
        "metadata_stripped": True,
    }


@app.get("/api/health")
def health():
    return {"ok": True, "model": gemini.model, "key_set": bool(gemini.api_key)}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/label")
def label_page():
    return FileResponse(ROOT / "static" / "label.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
