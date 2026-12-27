#!/usr/bin/env python3
"""Readora OCR server - Gemini vision edition (no SDK, stdlib only).

GET  /   -> "OCR server ready"
POST /   -> body: base64 JPEG (text/plain; data: URL prefix tolerated)
            reply: plain text extracted from the image

Env:
  GEMINI_API_KEY         required - Google AI Studio API key
  GEMINI_MODEL           optional - default "gemini-helium"
  GEMINI_FALLBACK_MODEL  optional - used when the first model is overloaded
                         (default "gemini-3.5-flash-lite")
  GEMINI_THINKING        optional - minimal|low|medium|high (default minimal)
  OCR_PROMPT             optional - override the extraction prompt
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-helium").strip()
FALLBACK_MODEL = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip()
PROMPT = os.environ.get(
    "OCR_PROMPT",
    "Extract all visible text from this image exactly as it appears. "
    "Keep the original language, spelling and line breaks. "
    "Return only the extracted text - no translation, no description, no commentary, "
    "no markdown fences. If the image has no readable text, return an empty string.",
).strip()
MAX_BYTES = 12 * 1024 * 1024
PORT = int(os.environ.get("PORT", "8080"))
TIMEOUT = int(os.environ.get("GEMINI_TIMEOUT", "90"))
THINKING = os.environ.get("GEMINI_THINKING", "minimal").strip()


def api_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def collect_texts(node, out):
    """Walk the interaction JSON and collect model_output text parts."""
    if isinstance(node, dict):
        if node.get("type") == "model_output":
            for part in node.get("content") or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    out.append(part["text"])
            return
        for v in node.values():
            collect_texts(v, out)
    elif isinstance(node, list):
        for v in node:
            collect_texts(v, out)


def _squash(text, limit=200):
    return re.sub(r"\s+", " ", text).strip()[:limit]


def error_message(raw):
    try:
        obj = json.loads(raw)
    except Exception:
        return _squash(raw)
    if isinstance(obj, list) and obj:
        obj = obj[0]
    err = obj.get("error") if isinstance(obj, dict) else None
    if isinstance(err, dict):
        msg = err.get("message") or err.get("status") or ""
        code = err.get("code") or ""
        return _squash("%s %s" % (code, msg))
    if isinstance(obj, dict) and obj.get("status") and obj.get("status") != "completed":
        return "interaction status %s" % obj.get("status")
    return _squash(raw)


def call_model(model, b64):
    """One Gemini call. Returns (text|None, error|None, retryable)."""
    key = api_key()
    body = {
        "model": model,
        "store": False,
        "input": [
            {"type": "text", "text": PROMPT},
            {"type": "image", "data": b64, "mime_type": "image/jpeg"},
        ],
        "generation_config": {
            "thinking_level": THINKING,
            "temperature": 0,
            "max_output_tokens": 2048,
        },
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=data,
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        msg = error_message(e.read().decode("utf-8", "replace"))
        retryable = (
            e.code in (429, 500, 502, 503, 504)
            or "unavailable" in msg.lower()
            or "overloaded" in msg.lower()
        )
        sys.stderr.write("[ocr] %s failed in %.1fs: %s\n" % (model, time.time() - t0, msg))
        return None, msg, retryable
    except Exception as e:  # timeouts, DNS, TLS
        sys.stderr.write("[ocr] %s error in %.1fs: %s\n" % (model, time.time() - t0, e))
        return None, "request failed: %s" % str(e)[:150], True

    elapsed = time.time() - t0
    try:
        obj = json.loads(raw)
    except Exception:
        sys.stderr.write("[ocr] %s unreadable in %.1fs\n" % (model, elapsed))
        return None, "unreadable response: " + raw[:200], False

    texts = []
    collect_texts(obj, texts)
    if not texts and isinstance(obj, dict) and isinstance(obj.get("output_text"), str):
        texts = [obj["output_text"]]
    text = "\n".join(t.strip() for t in texts if t and t.strip())
    if not text:
        status = obj.get("status") if isinstance(obj, dict) else None
        sys.stderr.write("[ocr] %s empty in %.1fs (status=%s)\n" % (model, elapsed, status))
        if status and status != "completed":
            return None, "interaction status %s" % status, True
        return None, "no text found", False
    sys.stderr.write("[ocr] %s ok in %.1fs, %d chars\n" % (model, elapsed, len(text)))
    return text, None, False


def ocr(b64: str) -> str:
    if not api_key():
        return "ERROR: GEMINI_API_KEY not set on the server"

    models = [MODEL]
    if FALLBACK_MODEL and FALLBACK_MODEL != MODEL:
        models.append(FALLBACK_MODEL)

    last_err = None
    for model in models:
        text, err, retryable = call_model(model, b64)
        if text:
            return text
        last_err = err
        if not retryable:
            break
    return "ERROR: " + (last_err or "unknown failure")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code: int, body: str):
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200, "OCR server ready")

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > MAX_BYTES:
            return self._send(400, "ERROR: bad or empty body")
        body = self.rfile.read(n).decode("utf-8", "replace").strip()
        body = re.sub(r"^data:[^,]*,", "", body)
        body = re.sub(r"\s+", "", body)
        if len(body) < 100:
            return self._send(400, "ERROR: body too small for base64 image")
        try:
            base64.b64decode(body + "=" * (-len(body) % 4))
        except Exception:
            return self._send(400, "ERROR: invalid base64")
        self._send(200, ocr(body))

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    sys.stderr.write(
        "Readora OCR (Gemini) on port %d, model=%s fallback=%s thinking=%s key=%s\n"
        % (PORT, MODEL, FALLBACK_MODEL, THINKING, "set" if api_key() else "MISSING")
    )
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
