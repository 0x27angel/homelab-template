#!/usr/bin/env python3
"""Sherlock web wrapper — stdlib only.

Upstream Sherlock is a CLI with no HTTP server, so Godoxy cannot route it
directly. This wrapper runs the `sherlock` binary as a job:

  POST /api/search   {usernames[], sites[], nsfw, timeout} -> {job_id} (202)
  GET  /api/jobs/<id>                                       -> job + results
  GET  /api/jobs                                            -> recent jobs
  GET  /healthz                                             -> {"ok": true}
  GET  /                                                      -> search page

Auth is not handled here: the Godoxy OIDC middleware (admin group, shared
Pocket ID client) is the only door. Results persist as JSON under
$DATA_DIR/results/ so history survives recreates.
"""
import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", "8080"))
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
RESULTS_DIR = DATA_DIR / "results"
SHERLOCK_BIN = os.environ.get("SHERLOCK_BIN", "sherlock")
MAX_JOBS_RUNNING = 2
JOB_TIMEOUT_CAP_S = 300

USERNAME_RE = re.compile(r"^[A-Za-z0-9._\-?{}]{1,80}$")
SITE_RE = re.compile(r"^[A-Za-z0-9 ._\-]{1,64}$")
JOB_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}-[0-9a-f]{8}$")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
CHECKING_RE = re.compile(r"Checking username (\S+) on:")
FOUND_RE = re.compile(r"^\[\+\]\s+(.+?):\s+(https?://\S+)\s*$")

_semaphore = threading.BoundedSemaphore(MAX_JOBS_RUNNING)
_jobs_lock = threading.Lock()
_jobs = {}  # job_id -> dict (mirrors the on-disk JSON)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _save(job):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RESULTS_DIR / (job["id"] + ".json.tmp")
    tmp.write_text(json.dumps(job, indent=2), encoding="utf-8")
    os.replace(tmp, RESULTS_DIR / (job["id"] + ".json"))


def _load(job_id):
    path = RESULTS_DIR / (job_id + ".json")
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _parse_output(text, usernames):
    found = []
    current = usernames[0] if len(usernames) == 1 else None
    for raw in text.replace("\r", "\n").splitlines():
        line = ANSI_RE.sub("", raw).strip()
        m = CHECKING_RE.search(line)
        if m:
            current = m.group(1)
            continue
        m = FOUND_RE.match(line)
        if m:
            found.append({"username": current, "site": m.group(1).strip(), "url": m.group(2)})
    return found


def _run_job(job):
    started = time.monotonic()
    job["status"] = "running"
    with _jobs_lock:
        _jobs[job["id"]] = job
    _save(job)
    workdir = Path("/tmp") / job["id"]
    workdir.mkdir(parents=True, exist_ok=True)
    cmd = [SHERLOCK_BIN, *job["usernames"], "--print-found", "--no-color",
           "--timeout", str(job["timeout"])]
    if job["nsfw"]:
        cmd.append("--nsfw")
    for site in job["sites"]:
        cmd += ["--site", site]
    log = ""
    rc = None
    try:
        proc = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True,
                              timeout=JOB_TIMEOUT_CAP_S)
        rc = proc.returncode
        log = (proc.stdout or "") + (proc.stderr or "")
        job["status"] = "done" if rc == 0 else "error"
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        log = out + f"\n[wrapper] job killed after {JOB_TIMEOUT_CAP_S}s cap\n"
        job["status"] = "error"
    except OSError as exc:  # binary missing etc.
        log = f"[wrapper] failed to launch sherlock: {exc}\n"
        job["status"] = "error"
    finally:
        # Sherlock also writes <username>.txt in cwd; keep it in the log tail.
        for txt in sorted(workdir.glob("*.txt")):
            try:
                log += f"\n--- {txt.name} ---\n" + txt.read_text(errors="replace")
            except OSError:
                pass
    job["exit_code"] = rc
    job["duration_s"] = round(time.monotonic() - started, 1)
    job["finished_at"] = _now()
    job["found"] = _parse_output(log, job["usernames"])
    job["log"] = ANSI_RE.sub("", log)[-65536:]
    with _jobs_lock:
        _jobs[job["id"]] = job
    _save(job)


def _validate(payload):
    if not isinstance(payload, dict):
        return None, "JSON object expected"
    usernames = payload.get("usernames") or []
    if isinstance(usernames, str):
        usernames = re.split(r"[\s,]+", usernames.strip())
    usernames = [u for u in (str(u).strip() for u in usernames) if u]
    if not (1 <= len(usernames) <= 5):
        return None, "1–5 usernames required"
    for u in usernames:
        if not USERNAME_RE.match(u):
            return None, f"invalid username: {u!r} (allowed: letters, digits, . _ - and Sherlock's variant syntax)"
    sites = payload.get("sites") or []
    if isinstance(sites, str):
        sites = [s.strip() for s in sites.split(",") if s.strip()]
    sites = [str(s).strip() for s in sites][:20]
    for s in sites:
        if not SITE_RE.match(s):
            return None, f"invalid site name: {s!r}"
    try:
        timeout = int(payload.get("timeout", 15))
    except (TypeError, ValueError):
        return None, "timeout must be a number"
    timeout = max(5, min(30, timeout))
    job = {
        "id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8],
        "created_at": _now(),
        "finished_at": None,
        "usernames": usernames,
        "sites": sites,
        "nsfw": bool(payload.get("nsfw")),
        "timeout": timeout,
        "status": "queued",
        "exit_code": None,
        "duration_s": None,
        "found": [],
        "log": "",
    }
    return job, None


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sherlock — username search</title>
<style>
body{font-family:system-ui,sans-serif;background:#0f1115;color:#e6e9ee;margin:0;padding:20px}
main{max-width:760px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}
p.sub{color:#9aa3ad;margin:0 0 18px;font-size:14px}
label{display:block;font-size:13px;color:#9aa3ad;margin:14px 0 4px}
input[type=text]{width:100%;box-sizing:border-box;padding:10px;border-radius:8px;border:1px solid #2a3038;background:#171b21;color:#e6e9ee}
.row{display:flex;gap:16px;flex-wrap:wrap;align-items:end}
.row select{padding:9px;border-radius:8px;border:1px solid #2a3038;background:#171b21;color:#e6e9ee}
button{background:#3b82f6;color:#fff;border:0;padding:11px 22px;border-radius:8px;font-size:15px;cursor:pointer}
button:disabled{opacity:.5;cursor:wait}
table{border-collapse:collapse;width:100%;margin-top:14px;font-size:14px}
td,th{border-bottom:1px solid #232830;padding:7px 8px;text-align:left}
a{color:#7db4ff}
pre{background:#171b21;border:1px solid #232830;border-radius:8px;padding:12px;overflow:auto;max-height:300px;font-size:12px;white-space:pre-wrap}
#status{margin-top:14px;color:#9aa3ad}
.hist{margin-top:26px;font-size:13px;color:#9aa3ad}
.hist li{margin:4px 0;cursor:pointer}
.hist li:hover{color:#e6e9ee}
</style></head><body><main>
<h1>🔎 Sherlock</h1>
<p class="sub">Hunt a username across 400+ social networks. A “found” result is a lead, not proof — open the profile and check it yourself.</p>
<form id="f">
<label for="u">Username(s) — space/comma separated, max 5. Use <code>{?}</code> for variants (e.g. <code>john{?}doe</code>)</label>
<input type="text" id="u" required placeholder="torvalds">
<label for="s">Sites (optional, comma separated — blank = all)</label>
<input type="text" id="s" placeholder="GitHub, GitLab, Reddit">
<div class="row">
<div><label for="t">Per-site timeout (s)</label>
<select id="t"><option>10</option><option selected>15</option><option>30</option></select></div>
<label style="margin:0"><input type="checkbox" id="n"> Include NSFW sites</label>
<button type="submit" id="b">Search</button>
</div></form>
<div id="status"></div>
<div id="out"></div>
<div class="hist"><h3>History</h3><ul id="hist"></ul></div>
<script>
const $=id=>document.getElementById(id);
function esc(s){const d=document.createElement('div');d.textContent=s;return d.innerHTML;}
async function loadHist(){
  const r=await fetch('/api/jobs');const jobs=await r.json();
  $('hist').innerHTML=jobs.map(j=>`<li data-j="${j.id}">`+esc(j.created_at)+' — '+esc(j.usernames.join(', '))+' ('+esc(j.status)+', '+j.found_count+' found)</li>').join('')||'<li>No searches yet.</li>';
  document.querySelectorAll('#hist li[data-j]').forEach(li=>li.onclick=()=>poll(li.dataset.j,true));
}
async function poll(id,once){
  $('status').textContent='Running… a full scan can take 1–3 minutes.';
  while(true){
    const r=await fetch('/api/jobs/'+id);if(!r.ok){$('status').textContent='Job not found.';return;}
    const j=await r.json();render(j);
    if(j.status!=='running'&&j.status!=='queued'){break;}
    if(once){return;}
    await new Promise(res=>setTimeout(res,2500));
  }
  $('b').disabled=false;loadHist();
}
function render(j){
  $('status').textContent=j.status+(j.duration_s?` — ${j.duration_s}s`:'')+` — ${j.found.length} found`;
  let h='';
  if(j.found.length){
    h='<table><tr><th>Username</th><th>Site</th><th>Profile</th></tr>';
    for(const f of j.found){
      const url=/^https?:\\/\\//.test(f.url||'')?f.url:'#';
      h+=`<tr><td>${esc(f.username||'')}</td><td>${esc(f.site)}</td><td><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a></td></tr>`;
    }
    h+='</table>';
  }
  if(j.log){h+='<pre>'+esc(j.log)+'</pre>';}
  $('out').innerHTML=h;
}
$('f').addEventListener('submit',async e=>{
  e.preventDefault();$('b').disabled=true;$('out').innerHTML='';
  const body={usernames:$('u').value,sites:$('s').value,timeout:+$('t').value,nsfw:$('n').checked};
  const r=await fetch('/api/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const res=await r.json();
  if(!r.ok){$('status').textContent=res.error||('Error '+r.status);$('b').disabled=false;return;}
  poll(res.job_id);
});
loadHist();
</script></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "SherlockWrapper/1.0"

    def log_message(self, *args):  # keep container logs quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj))

    def do_GET(self):
        if self.path == "/healthz":
            return self._json(200, {"ok": True})
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/api/jobs":
            with _jobs_lock:
                known = dict(_jobs)
            if not known and RESULTS_DIR.is_dir():
                for p in RESULTS_DIR.glob("*.json"):
                    if JOB_ID_RE.match(p.stem):
                        j = _load(p.stem)
                        if j:
                            known[j["id"]] = j
            out = [{"id": j["id"], "created_at": j.get("created_at"),
                    "usernames": j.get("usernames", []), "status": j.get("status"),
                    "found_count": len(j.get("found", []))}
                   for j in known.values()]
            out.sort(key=lambda x: x["created_at"] or "", reverse=True)
            return self._json(200, out[:50])
        if self.path.startswith("/api/jobs/"):
            job_id = self.path.split("/", 3)[-1]
            if not JOB_ID_RE.match(job_id):
                return self._json(404, {"error": "unknown job"})
            with _jobs_lock:
                job = _jobs.get(job_id)
            job = job or _load(job_id)
            if not job:
                return self._json(404, {"error": "unknown job"})
            return self._json(200, job)
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/search":
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > 65536:
            return self._json(413, {"error": "body too large"})
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._json(400, {"error": "invalid JSON"})
        job, err = _validate(payload)
        if err:
            return self._json(400, {"error": err})
        if not _semaphore.acquire(blocking=False):
            return self._json(429, {"error": "two searches already running — wait for one to finish"})
        threading.Thread(target=_run_job, args=(job,), daemon=True).start()
        # Release the slot when the worker finishes by wrapping via a watcher.
        def _release():
            # Worker thread identity is not tracked; poll the job state instead.
            while job.get("status") in ("queued", "running"):
                time.sleep(1)
            _semaphore.release()
        threading.Thread(target=_release, daemon=True).start()
        return self._json(202, {"job_id": job["id"], "status": "queued"})


if __name__ == "__main__":
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
