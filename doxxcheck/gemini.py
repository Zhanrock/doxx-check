"""Minimal Gemini REST client with structured JSON output and an on-disk cache.

The cache (keyed by model + prompt + image hash) makes demo recordings instant and repeatable.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from pathlib import Path

import httpx

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


LOG = Path(os.environ.get("DOXX_LOG", "logs/gemini.log"))


def _log(msg: str) -> None:
    """Print and append to logs/gemini.log (timings and errors only, never images or keys)."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print("[gemini]", line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


class GeminiError(RuntimeError):
    pass


class Gemini:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 cache_dir: str | None = None, timeout: float | None = None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
        cache = cache_dir if cache_dir is not None else os.environ.get("DOXX_CACHE_DIR", ".cache")
        self.cache = Path(cache) if cache else None
        self.timeout = timeout or float(os.environ.get("GEMINI_TIMEOUT", "240"))
        # optional: "low" makes thinking models answer much faster; unset = model default
        self.thinking = os.environ.get("GEMINI_THINKING_LEVEL", "").strip()
        # seconds between real API calls; the eval sets this to stay under free-tier rate limits
        self.min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "0"))
        self._last = 0.0
        self.calls = 0

    def ask(self, prompt: str, image, mime: str, schema: dict, temperature: float = 0.2) -> dict:
        """`image` is one image (bytes), a list of images (labelled "Photo 1", "Photo 2", ...), or None."""
        images = [] if image is None else [image] if isinstance(image, (bytes, bytearray)) else list(image)
        h = hashlib.sha256(self.model.encode() + prompt.encode() + json.dumps(schema, sort_keys=True).encode())
        for im in images:
            h.update(hashlib.sha256(im).digest())
        key = h.hexdigest()
        if self.cache:
            hit = self.cache / f"{key}.json"
            if hit.exists():
                return json.loads(hit.read_text())
        out = self._call(prompt, images, mime, schema, temperature)
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{key}.json").write_text(json.dumps(out))
        return out

    def _call(self, prompt, images, mime, schema, temperature) -> dict:
        if not self.api_key:
            raise GeminiError("GEMINI_API_KEY is not set")
        parts = []
        for i, im in enumerate(images, 1):
            if len(images) > 1:
                parts.append({"text": f"Photo {i}:"})
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(im).decode()}})
        parts.append({"text": prompt})
        body = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
                "temperature": temperature,
            },
        }
        if self.thinking:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking}
        last = None
        for attempt in range(5):  # free tier returns 429/503 under load
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.calls += 1
            t0 = time.time()
            try:
                r = httpx.post(API.format(model=self.model), json=body, timeout=self.timeout,
                               headers={"x-goog-api-key": self.api_key})
            except httpx.TimeoutException:
                _log(f"{self.model} {len(images)} image(s) prompt={prompt[:40]!r} -> TIMEOUT after {time.time() - t0:.1f}s")
                raise GeminiError(f"Gemini took longer than {self.timeout:.0f}s. Try GEMINI_THINKING_LEVEL=low in .env, "
                                  "or a faster model in GEMINI_MODEL.")
            except httpx.HTTPError as e:
                raise GeminiError(f"Could not reach Gemini: {e.__class__.__name__}: {e}")
            _log(f"{self.model} {len(images)} image(s) prompt={prompt[:40]!r} -> HTTP {r.status_code} in {time.time() - t0:.1f}s"
                 + ("" if r.status_code == 200 else f" body={r.text[:300]!r}"))
            if r.status_code in (429, 500, 503):
                last = r
                time.sleep(min(60, 5 * 2 ** attempt))
                continue
            if r.status_code != 200:
                raise GeminiError(f"Gemini HTTP {r.status_code}: {r.text[:300]}")
            try:
                parts = r.json()["candidates"][0]["content"]["parts"]
                text = next(p["text"] for p in parts if "text" in p and not p.get("thought"))
                return json.loads(text)
            except (KeyError, IndexError, StopIteration, json.JSONDecodeError) as e:
                raise GeminiError(f"Unexpected Gemini response: {r.text[:300]}") from e
        raise GeminiError(f"Gemini busy after retries: HTTP {last.status_code if last else '?'}")
