# Readora OCR server

POST / -> base64 JPEG as text/plain -> plain text (tesseract, ara+eng)
GET  / -> "OCR server ready"

Deploy on Render (free, Docker): New Web Service -> this repo -> Render reads the Dockerfile.
Sketch: SERVER_URL = the service URL (no /exec, no redirect follow needed).
Free tier sleeps after 15 min idle: the first request after that takes ~30-60s.
