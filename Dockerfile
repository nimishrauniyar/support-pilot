# A slim Python base keeps the production API image smaller than a full build image.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# The image needs only an unprivileged account; Python wheels supply their own runtime pieces.
RUN groupadd --system supportpilot \
    && useradd --system --gid supportpilot --create-home supportpilot

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=supportpilot:supportpilot . .
RUN mkdir -p /app/chroma_db && chown -R supportpilot:supportpilot /app

USER supportpilot

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
