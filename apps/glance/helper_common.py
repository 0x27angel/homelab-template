#!/usr/bin/env python3
"""Shared scaffold for the Glance helper services in this directory.

Every helper is a single-file stdlib HTTP service: it polls an upstream API on
a background thread, caches the result for a TTL, and serves JSON on a private
port for Glance to poll. This module holds the pieces that were copy-pasted
into all five helpers:

  * ``HelperHandler`` — BaseHTTPRequestHandler base with silent access logs,
    a JSON ``_send`` responder, and a raw ``_send_bytes`` for non-dict bodies.
  * ``http_get`` / ``http_json`` — urllib.request wrapper (GET or POST) that
    returns bytes / parsed JSON.
  * ``TTLCache`` — thread-safe key -> value cache with a per-key TTL.
  * ``make_server`` — the ThreadingHTTPServer bootstrap.

Constraints: Python 3 stdlib only (the containers have no pip) and no imports
from the helper modules. It is mounted read-only at /app/helper_common.py
beside each helper script.
"""
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

__all__ = ["HelperHandler", "TTLCache", "http_get", "http_json", "make_server"]


def http_get(url, data=None, headers=None, timeout=25):
    """Open ``url`` (GET, or POST when ``data`` is bytes) and return the body.

    Thin wrapper so callers do not repeat Request/urlopen; raises whatever
    urllib raises (HTTPError, URLError, socket.timeout) for the caller to
    handle, exactly as the inline copies did.
    """
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_json(url, data=None, headers=None, timeout=25):
    """Fetch ``url`` and decode the body as JSON (UTF-8)."""
    return json.loads(http_get(url, data=data, headers=headers, timeout=timeout).decode("utf-8"))


class TTLCache:
    """Thread-safe key -> value cache with a per-key TTL.

    ``get(key, ttl)`` returns the value only while it is younger than ``ttl``
    seconds, else ``None``. ``ttl <= 0`` always misses (the STATES_CACHE_S=0
    escape hatch). ``age(key)`` returns seconds since the value was stored.
    """

    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key, ttl, default=None):
        """Return the cached value if younger than ``ttl``, else ``default``."""
        if ttl <= 0:
            return default
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return default
            value, stored = hit
            if time.time() - stored < ttl:
                return value
            del self._data[key]
            return default

    def put(self, key, value):
        with self._lock:
            self._data[key] = (value, time.time())

    def age(self, key):
        with self._lock:
            hit = self._data.get(key)
            return None if hit is None else time.time() - hit[1]

    def clear(self):
        with self._lock:
            self._data.clear()


class HelperHandler(BaseHTTPRequestHandler):
    """Request handler base: silent access log plus JSON/raw responders."""

    def log_message(self, format, *args):
        pass

    def _send_bytes(self, code, body, content_type="application/json", extra_headers=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send(self, obj, code=200):
        self._send_bytes(code, json.dumps(obj).encode())


def make_server(handler_cls, port, host="0.0.0.0"):
    """Bind a ThreadingHTTPServer for ``handler_cls`` (caller runs serve_forever)."""
    return ThreadingHTTPServer((host, port), handler_cls)
