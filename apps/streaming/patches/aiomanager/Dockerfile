# Baked AIOManager 2.1.0 + the local files that used to ride as read-only bind mounts.
# Base: upstream beta 2.1.0 (commit aefbba68) @ the digest below — it fixes the multi-chain
# clobber natively, so engine.js / one-active.js / reconciler.js are NOT copied (deleted).
#
# server/index.js is NOT copied: upstream's own 7-line preload is used. The internal endpoint needs
# no route registration — upstream main.js has already called listen() by the time a hook runs, so
# it is answered from the deviceAuthHook onRequest seam in auth.js instead.
#
# Ported: ADR 027 (internal-chain endpoint via the auth.js hook seam), ADR 028/029, Spec 030 R2
# and Spec 032 T5 (internal-chain*.js, sync-blob.js, scripts/).
FROM ghcr.io/sonicx161/aiomanager:beta@sha256:976bb979cda226b5c9ad4c18621ed2f437335f05d11f89c1781ea5f211e92e14

COPY auth.js /app/server/auth.js
COPY internal-chain.js /app/server/routes/internal-chain.js
COPY internal-chain-core.js /app/server/routes/internal-chain-core.js
COPY internal-chain-account.js /app/server/routes/internal-chain-account.js
COPY internal-chain-blob.js /app/server/routes/internal-chain-blob.js
COPY internal-chain-list.js /app/server/routes/internal-chain-list.js
COPY sync-blob.js /app/server/routes/sync-blob.js
COPY scripts /app/server/scripts
