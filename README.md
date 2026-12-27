# Readora OCR server (Gemini vision)

POST / -> base64 JPEG as text/plain -> plain text (Gemini vision, Arabic + English)
GET  / -> "OCR server ready"

Env: GEMINI_API_KEY (required), GEMINI_MODEL (default gemini-helium), OCR_PROMPT (optional).

Deploy: Render web service from this repo (Docker, free plan). Set GEMINI_API_KEY in the
service's Environment tab. Key from https://aistudio.google.com/apikey

Free plan sleeps after 15 min idle: the first request after that takes ~50s.
server.py is the older tesseract version (unused).
