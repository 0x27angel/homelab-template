# Sherlock — upstream is a CLI (ENTRYPOINT ["sherlock"], no HTTP port), so
# Godoxy cannot route the published image directly. This Dockerfile mirrors
# upstream's own build (python:3.12-slim + pip sherlock-project) pinned to
# the current release on a maintained base, instead of the stale
# python:3.12-slim-bullseye in sherlock/sherlock:0.16.0 (164 HIGH/CRITICAL
# Trivy findings, mostly the EOL bullseye base). Bump SHERLOCK_VERSION to
# upgrade; the wrapper (app.py, bind-mounted) is unchanged by design.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ARG SHERLOCK_VERSION=0.16.2

ENV SHERLOCK_ENV=docker \
    PYTHONDONTWRITEBYTECODE=1

RUN pip3 install --no-cache-dir "sherlock-project==${SHERLOCK_VERSION}"

WORKDIR /sherlock
ENTRYPOINT ["sherlock"]
