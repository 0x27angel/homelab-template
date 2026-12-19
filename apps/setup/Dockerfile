# Provisioner service. Base digest pinned per ADR 015 (same base as nuvio-relay).
FROM python:3.13-alpine@sha256:8bcfa47b04b853a17aaf909362b847b2112fd6ec4105ea553ef9a43bafbb5916

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ /app/
RUN adduser -D -u 10001 setup && mkdir -p /data && chown -R setup:setup /app /data
USER setup

EXPOSE 8080
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
