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
        fallbacks = os.environ.get("GEMINI_FALLBACK_MODELS",
                                   "gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-3.5-flash-lite")
        self.models = [self.model] + [m.strip() for m in fallbacks.split(",") if m.strip() and m.strip() != self.model]
        cache = cache_dir if cache_dir is not None else os.environ.get("DOXX_CACHE_DIR", ".cache")
        self.cache = Path(cache) if cache else None
        self.timeout = timeout or float(os.environ.get("GEMINI_TIMEOUT", "120"))
        # optional: "low" makes thinking models answer much faster; unset = model default
        self.thinking = os.environ.get("GEMINI_THINKING_LEVEL", "").strip()
        # seconds between real API calls; the eval sets this to stay under free-tier rate limits
        self.min_interval = float(os.environ.get("GEMINI_MIN_INTERVAL", "0"))
        self._last = 0.0
        self.calls = 0
        self.last_model = None
        self.models_used: dict = {}
        # DOXX_CACHE_ANY_MODEL=1 reuses cached answers from fallback models too (fast demo replays)
        self.cache_any_model = os.environ.get("DOXX_CACHE_ANY_MODEL", "") == "1"
        self._busy_until: dict = {}  # model -> time it may be tried again after a 503/429/timeout
        self.cooldown = float(os.environ.get("GEMINI_COOLDOWN", "300"))
        # when every model is busy: how many times to run the whole chain, and how long to wait between
        self.retry_cycles = max(1, int(os.environ.get("GEMINI_RETRY_CYCLES", "2")))
        self.cycle_wait = float(os.environ.get("GEMINI_CYCLE_WAIT", "60"))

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
                entry = json.loads(hit.read_text())
                # entries record which model answered; a fallback's answer is reused only if allowed,
                # so a weak model's result never silently stands in for the main model's
                if "answered_by" in entry and (entry["answered_by"] == self.model or self.cache_any_model):
                    self._count(entry["answered_by"] + " (cached)")
                    return entry["out"]
        out = self._call(prompt, images, mime, schema, temperature)
        self._count(self.last_model)
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{key}.json").write_text(json.dumps({"answered_by": self.last_model, "out": out}))
        return out

    def _count(self, model) -> None:
        self.models_used[model] = self.models_used.get(model, 0) + 1

    def _call(self, prompt, images, mime, schema, temperature) -> dict:
        """Try the model chain; if every model is busy, wait and try the whole chain again."""
        for cycle in range(self.retry_cycles):
            try:
                return self._call_once(prompt, images, mime, schema, temperature)
            except GeminiError as e:
                if not str(e).startswith("All models busy") or cycle == self.retry_cycles - 1:
                    raise
                _log(f"all models busy; waiting {self.cycle_wait:.0f}s before retrying the chain ({cycle + 1}/{self.retry_cycles - 1})")
                time.sleep(self.cycle_wait)
                self._busy_until = {m: t for m, t in self._busy_until.items() if t == float("inf")}  # keep 404s only

    def _call_once(self, prompt, images, mime, schema, temperature) -> dict:
        if not self.api_key:
            raise GeminiError("GEMINI_API_KEY is not set")
        parts = []
        for i, im in enumerate(images, 1):
            if len(images) > 1:
                parts.append({"text": f"Photo {i}:"})
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(im).decode()}})
        parts.append({"text": prompt})
        errors = []
        now = time.time()
        ready = [m for m in self.models if self._busy_until.get(m, 0) <= now] or self.models[-1:]
        for model in ready:  # overloaded or missing model -> try the next one
            body = {"contents": [{"parts": parts}],
                    "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema,
                                         "temperature": temperature}}
            if self.thinking:
                body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking}
            r = None
            for attempt in range(2):
                r = self._post(model, body, prompt, len(images))
                if r is None:  # timed out: don't wait on this model again
                    break
                if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in body["generationConfig"]:
                    del body["generationConfig"]["thinkingConfig"]  # this model has no thinking levels
                    continue
                if r.status_code in (429, 500, 503) and attempt < 1:
                    time.sleep(3 * (attempt + 1))
                    continue
                break
            if r is None:
                errors.append(f"{model}: timed out after {self.timeout:.0f}s")
                self._busy_until[model] = time.time() + self.cooldown
                continue
            if r.status_code == 200:
                try:
                    out_parts = r.json()["candidates"][0]["content"]["parts"]
                    text = next(p["text"] for p in out_parts if "text" in p and not p.get("thought"))
                    self.last_model = model
                    return json.loads(text)
                except (KeyError, IndexError, StopIteration, json.JSONDecodeError) as e:
                    raise GeminiError(f"Unexpected Gemini response from {model}: {r.text[:300]}") from e
            errors.append(f"{model}: HTTP {r.status_code}")
            if r.status_code in (429, 500, 503):
                self._busy_until[model] = time.time() + self.cooldown  # skip it for a while
            elif r.status_code == 404:
                self._busy_until[model] = float("inf")
            if r.status_code not in (404, 429, 500, 503):
                raise GeminiError(f"Gemini HTTP {r.status_code} from {model}: {r.text[:300]}")
        raise GeminiError("All models busy or unavailable (" + "; ".join(errors) + "). Wait a minute and try again, "
                          "or set GEMINI_MODEL / GEMINI_FALLBACK_MODELS to models listed at /api/models.")

    def _post(self, model, body, prompt, n_images):
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        self.calls += 1
        t0 = time.time()
        try:
            r = httpx.post(API.format(model=model), json=body, timeout=self.timeout,
                           headers={"x-goog-api-key": self.api_key})
        except httpx.TimeoutException:
            _log(f"{model} {n_images} image(s) prompt={prompt[:40]!r} -> TIMEOUT after {time.time() - t0:.1f}s")
            return None
        except httpx.HTTPError as e:
            raise GeminiError(f"Could not reach Gemini: {e.__class__.__name__}: {e}")
        _log(f"{model} {n_images} image(s) prompt={prompt[:40]!r} -> HTTP {r.status_code} in {time.time() - t0:.1f}s"
             + ("" if r.status_code == 200 else f" body={r.text[:300]!r}"))
        return r

    def list_models(self) -> list:
        """Models this key can call with generateContent (for picking GEMINI_MODEL)."""
        r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 200},
                      headers={"x-goog-api-key": self.api_key}, timeout=30)
        if r.status_code != 200:
            raise GeminiError(f"Could not list models: HTTP {r.status_code}: {r.text[:200]}")
        return [m["name"].removeprefix("models/") for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
