# syntax=docker/dockerfile:1.7
#
# NuvioWeb (alphasquare404/NuvioWeb, GPL-3.0) — built locally from ./app at the
# pinned commit below. The published :stable image (built 2026-11-15) still
# ships alpine 3.23.4 with openssl 3.3.3: 3 CRITICAL (CVE-2026-31789 on
# libcrypto3/libssl3, CVE-2026-111497 on brotli-libs) at the 2026-11-22 scan.
# Building here means the shipped stage is current: nginx:alpine = alpine
# 3.24.4, 0 CRITICAL / 1 HIGH at the same scan. The node builder stage is
# discarded and never reaches the running container.
#
# Recipe is upstream's Dockerfile; only the base pins and build context differ.
# Browser config is NOT baked in: the startup hook writes /nuvio.env.js from
# container env, so a .env change needs `up -d --force-recreate`, not a rebuild.
# A source/commit change does need a rebuild.

FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS builder

WORKDIR /app

COPY app/package.json app/package-lock.json ./
RUN npm ci --no-audit --no-fund --ignore-scripts

COPY app/ ./

ARG NUVIO_BUILD_COMMIT=2ce199e8bbaf1720516a3a124f1e993c28add268
ENV NUVIO_BUILD_CHANNEL=local \
    NUVIO_BUILD_COMMIT=${NUVIO_BUILD_COMMIT}

RUN npm run build

FROM nginx:alpine@sha256:fb4658584bd9a916ffb6f6e365f97c25cfdb2923801f551ea08356e695f14ff7

COPY app/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html
COPY app/docker/nginx-entrypoint.d/40-nuvio-env.sh /docker-entrypoint.d/40-nuvio-env.sh
RUN chmod +x /docker-entrypoint.d/40-nuvio-env.sh

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
