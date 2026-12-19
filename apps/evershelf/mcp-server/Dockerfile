# EverShelf MCP server — vendored from ghcr.io/dadaloop82/evershelf
# (/var/www/html/mcp-server, MIT). Node 22 alpine, streamable HTTP transport.
FROM node:22-alpine

WORKDIR /app

COPY package*.json ./
RUN npm ci --no-audit --no-fund --ignore-scripts

COPY src ./src

EXPOSE 8787
CMD ["node", "src/http.js"]
