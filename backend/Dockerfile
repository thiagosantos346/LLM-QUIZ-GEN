# SPDX-License-Identifier: AGPL-3.0-only
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EXAM_ENGINE_DB=/app/storage/exam_engine.db \
    EXAM_ENGINE_ASSETS_DIR=/app/storage/assets \
    EXAM_ENGINE_CHROMA_DIR=/app/storage/chroma

WORKDIR /app

# System libraries needed by PyMuPDF / cryptography wheels
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY src ./src

RUN pip install --upgrade pip \
    && pip install .

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/storage/assets /app/storage/chroma /app/storage/documents \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "src.presentation.main:app", "--host", "0.0.0.0", "--port", "8000"]
