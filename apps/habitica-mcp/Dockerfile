# habitica-mcp-server 0.0.5 in a container, with Habitica's required x-client header
# patched in at build time (upstream omits it -> every API call is HTTP 400
# "Missing x-client headers"). See README.md and patch-x-client.mjs.
FROM node:22-alpine

ENV NODE_ENV=production
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund && npm cache clean --force

COPY patch-x-client.mjs ./
# Fails the build if the upstream anchor moved (i.e. the patch no longer applies).
RUN node patch-x-client.mjs

# Stable entrypoint path: the package installs to /app/node_modules/habitica-mcp-server,
# Hermes execs `sh /app/run.sh` (see README), which exports the two HABITICA_* values
# from the mounted profile .env before starting the server.
RUN ln -s /app/node_modules/habitica-mcp-server/index.js /app/index.js
COPY run.sh /app/run.sh

USER node
# Idle by design: the server is stdio-only and Hermes attaches per session with
#   docker exec -i habitica-mcp node /app/index.js
CMD ["tail", "-f", "/dev/null"]
