#!/usr/bin/env python3
"""Readora OCR server - tiny, dependency-free.

GET  /          -> "OCR server ready"
POST /          -> body: base64 JPEG (text/plain, data: prefix tolerated)
                   reply: plain text (UTF-8)
Optional header X-OCR-Lang: e.g. "ara+eng" (default from OCR_LANG env).
"""
import base64
import os
import re
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OCR_LANG = os.environ.get("OCR_LANG", "ara+eng")
MAX_BYTES = 12 * 1024 * 1024
PORT = int(os.environ.get("PORT", "8080"))


def ocr_bytes(data: bytes, lang: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".jpg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        out = subprocess.run(
            ["tesseract", path, "stdout", "-l", lang, "--psm", "3"],
            capture_output=True, timeout=60,
        )
        if out.returncode != 0:
            err = out.stderr.decode("utf-8", "replace").strip().splitlines()
            return "ERROR: " + (err[-1] if err else "tesseract failed")[:200]
        return out.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return "ERROR: OCR timeout"
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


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
            data = base64.b64decode(body + "=" * (-len(body) % 4))
        except Exception:
            return self._send(400, "ERROR: invalid base64")
        lang = (self.headers.get("X-OCR-Lang") or OCR_LANG).strip() or OCR_LANG
        text = ocr_bytes(data, lang)
        self._send(200, text if text else "ERROR: no text found")

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
