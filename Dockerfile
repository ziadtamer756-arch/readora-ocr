FROM python:3.12-slim
WORKDIR /app
COPY gemini_server.py /app/gemini_server.py
ENV PORT=8080
ENV GEMINI_MODEL=gemini-helium
EXPOSE 8080
CMD ["python3", "/app/gemini_server.py"]
