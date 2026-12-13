FROM python:3.11-slim AS deps
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim AS runtime
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd -r neuroflow && useradd -r -g neuroflow neuroflow
WORKDIR /app
COPY --from=deps /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=deps /usr/local/bin /usr/local/bin
COPY backend/ .
COPY pipelines/ ./pipelines/
COPY evaluation/ ./evaluation/
COPY infra/ ./infra/
RUN python - <<'PY'
from lxml import etree

minimum = (2, 11, 0)
assert etree.LIBXML_VERSION >= minimum, (
    f"lxml runtime uses vulnerable libxml2 {etree.LIBXML_VERSION}; expected >= {minimum}"
)
assert etree.LIBXML_COMPILED_VERSION >= minimum, (
    f"lxml was compiled with vulnerable libxml2 {etree.LIBXML_COMPILED_VERSION}; expected >= {minimum}"
)
print(f"Verified lxml runtime libxml2 version: {etree.LIBXML_VERSION}")
PY
RUN mkdir -p /data/ingestion \
    && chown -R neuroflow:neuroflow /app /data
USER neuroflow
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen(\"http://localhost:8000/health\")" || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
