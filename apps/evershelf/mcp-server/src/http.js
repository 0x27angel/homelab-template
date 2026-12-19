import http from 'node:http';
import crypto from 'node:crypto';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { createEverShelfApi, createMcpServer } from './create-server.js';

const port = parseInt(process.env.MCP_HTTP_PORT || '8787', 10);
const httpToken = process.env.MCP_HTTP_TOKEN || process.env.MCP_HTTP_SECRET || '';

const api = createEverShelfApi();

// Per-session transports keyed by session id, each with its OWN Protocol
// instance (SDK: connect() is one-shot; multi-session requires a server per
// transport). A single shared transport WEDGES after a session DELETE
// (observed 2026-08-09: fresh initialize started returning 400 until restart).
const transports = {};

const requestListener = async (req, res) => {
  // Optional bearer auth (MCP_HTTP_TOKEN), host-local by default.
  if (httpToken) {
    const auth = req.headers.authorization || '';
    if (!auth.startsWith('Bearer ' + httpToken)) {
      res.writeHead(401, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'unauthorized' }));
      return;
    }
  }

  const sessionId = req.headers['mcp-session-id'];
  let transport = sessionId ? transports[sessionId] : undefined;

  if (!transport) {
    transport = new StreamableHTTPServerTransport({
      sessionIdGenerator: () => crypto.randomUUID(),
    });
    // NOTE: transport.sessionId is undefined until the SDK processes the
    // initialize request — register it in the map AFTER handleRequest below.
    transport.onclose = () => {
      if (transport.sessionId) delete transports[transport.sessionId];
    };
    transport.onerror = (err) => {
      console.error('[evershelf-mcp-http] transport error:', err);
      if (transport.sessionId) delete transports[transport.sessionId];
    };
    const sessionServer = createMcpServer(api);
    try {
      await sessionServer.connect(transport);
    } catch (err) {
      console.error('[evershelf-mcp-http] connect error:', err);
      if (!res.headersSent) {
        res.writeHead(500, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: err.message || 'internal error' }));
      }
      return;
    }
  }

  let parsedBody;
  if (req.method === 'POST' || req.method === 'PUT' || req.method === 'PATCH') {
    let raw = '';
    for await (const chunk of req) raw += chunk;
    if (raw) {
      try {
        parsedBody = JSON.parse(raw);
      } catch {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Invalid JSON' }));
        return;
      }
    }
  }

  try {
    const _status = await transport.handleRequest(req, res, parsedBody);
    // Register now — sessionId is only populated after the initialize request.
    if (!sessionId && transport.sessionId) {
      transports[transport.sessionId] = transport;
      console.error(`[evershelf-mcp-http] registered session ${transport.sessionId}`);
    }
    console.error(`[evershelf-mcp-http] ${req.method} ${req.url} auth=${!!req.headers.authorization} session=${!!req.headers['mcp-session-id']} → ${_status || res.statusCode}`);
  } catch (err) {
    console.error('[evershelf-mcp-http] handleRequest error:', err);
    if (!res.headersSent) {
      res.writeHead(500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: err.message || 'internal error' }));
    }
  }
};

http.createServer(requestListener).listen(port, () => {
  console.error(`[evershelf-mcp-http] Listening on :${port}/mcp → ${process.env.EVERSHELF_URL || 'http://localhost'}`);
});
