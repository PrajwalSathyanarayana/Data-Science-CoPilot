# The Strata analysis server, as run on Railway (any Docker host works). The website is served separately (Vercel)
# and forwards /api/... here.
FROM python:3.12-slim

# Chromium exports the report's charts for the PDF (Kaleido drives it); the system package brings every library
# it needs. Fonts so chart text never falls back to boxes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Runs as a normal user, not root; working files go to /tmp (finished reports are kept in Supabase Storage)
RUN useradd -m -u 1000 user
ENV PYTHONUNBUFFERED=1 \
    BROWSER_PATH=/usr/bin/chromium \
    APP_ENV=production \
    REPORTS_DIR=/tmp/strata/reports \
    METRICS_LOG_PATH=/tmp/strata/metrics/runs.jsonl

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Only what the server needs: its code, the committed sample reports and their made-up data
COPY --chown=user backend backend
COPY --chown=user examples examples
COPY --chown=user samples samples

USER user
EXPOSE 8080
# One process: analyses run as background jobs inside it, on the port the host gives (PORT, else 8080). The
# visitor's address is read from the proxy's header, so per-network limits count each visitor. Trusting any sender
# is safe only because the container can be reached through Railway's proxy alone, which replaces that header
CMD ["sh", "-c", "exec uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips '*'"]
