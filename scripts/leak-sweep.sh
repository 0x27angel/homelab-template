#!/usr/bin/env bash
# Leak-sweep gate for homelab-template.
#
# Scans worktree paths + contents and every reachable git object/path/commit
# message for secret-shaped strings (private keys, JWTs, provider tokens,
# credential assignments, e-mail addresses) and, when provided, known private
# identifiers.
#
# Private identifiers come from the environment:
#   LEAK_SWEEP_DENYLIST       newline-separated identifiers
#   LEAK_SWEEP_DENYLIST_FILE  path to a file with one identifier per line
# Neither is part of this repository. Without them only generic rules run.
# Exits 1 on any finding. Never prints the matched value.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$HERE/.." rev-parse --show-toplevel 2>/dev/null || (cd "$HERE/.." && pwd))"
cd "$REPO_ROOT"

python3 - <<'PY'
import os
import re
import subprocess
import sys


def git_text(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def have_git():
    return git_text("rev-parse", "--is-inside-work-tree").returncode == 0


deny = []
seen = set()
for chunk in (os.environ.get("LEAK_SWEEP_DENYLIST", ""),):
    for line in chunk.splitlines():
        value = line.strip()
        if value and not value.startswith("#") and value not in seen:
            seen.add(value)
            deny.append(value)
denylist_file = os.environ.get("LEAK_SWEEP_DENYLIST_FILE", "")
if denylist_file and os.path.isfile(denylist_file):
    with open(denylist_file, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            value = line.strip()
            if value and not value.startswith("#") and value not in seen:
                seen.add(value)
                deny.append(value)

word_deny = [v for v in deny if re.fullmatch(r"[A-Za-z]+", v)]
sub_deny = [v for v in deny if v not in word_deny]
word_res = [re.compile(r"(?<![A-Za-z0-9_])" + re.escape(v) + r"(?![A-Za-z0-9_])") for v in word_deny]

GENERIC = [
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b")),
    ("openai-style-key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("stripe-key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("tailscale-key", re.compile(r"\btskey-(?:auth|api)-[A-Za-z0-9_-]{20,}\b")),
    ("telegram-bot-token", re.compile(r"\b[0-9]{8,10}:[A-Za-z0-9_-]{30,}\b")),
    ("age-secret-key", re.compile(r"\bAGE-SECRET-KEY-1[0-9A-Z]{20,}\b")),
    ("tailnet-host", re.compile(r"\b[a-z0-9][a-z0-9-]*\.ts\.net\b")),
]

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
EMAIL_ALLOW_DOMAINS = {
    "example.com", "example.net", "example.org", "example.invalid", "example.test",
    "company.com", "test.com", "test.local", "localhost",
    "github.com", "users.noreply.github.com",
}
EMAIL_ALLOW_LOCALS = {"git", "noreply", "no-reply"}
CONFIG_SUFFIXES = (
    ".env", ".env.example", ".example", ".yaml", ".yml", ".json", ".toml", ".ini",
    ".conf", ".properties", ".md", ".txt", ".sh", ".bash", ".cfg",
)
ALLOW_EMAIL_SUFFIXES = (".example.com", ".example.net", ".example.org", ".invalid", ".test", ".local")

ASSIGN = re.compile(
    r"""(?im)\b([A-Z0-9_.-]*(?:TOKEN|SECRET|PASSWORD|PASSWD|API[_-]?KEY|ACCESS[_-]?KEY|PRIVATE[_-]?KEY|ANON[_-]?KEY|CLIENT_SECRET)[A-Z0-9_.-]*)\b[ \t]*[:=][ \t]*['"]?([^\s'"]{8,})['"]?"""
)
ASSIGN_PLACEHOLDER_WORDS = (
    "example", "placeholder", "generate", "your-", "your_", "changeme", "redacted",
    "required", "default", "localhost", "dummy", "sample", "replace", "todo",
    "secret-value", "not-a-secret", "os.environ", "process.env", "getenv",
)
ASSIGN_FILE_KEY_PARTS = (
    "_FILE", "_PATH", "_NAME", "_USER", "_HOST", "_PORT", "_URL", "_DIR",
    "_ENV", "_SCOPE", "_HEADER",
)
ASSIGN_ALLOW_KEYS = {
    "SECRET_FILE", "SECRET_PATH", "PASSWORD_FILE", "TOKEN_FILE",
    "CLIENT_SECRET_FILE", "API_KEY_FILE", "PRIVATE_KEY_FILE",
}

HIT = 0
reported = set()
findings = []


def report(rule, where, line=None):
    global HIT
    key = (rule, where, line)
    if key in reported:
        return
    reported.add(key)
    HIT += 1
    loc = where if line is None else f"{where}:{line}"
    findings.append((rule, loc))


def scan_path(label):
    base = label.rsplit("/", 1)[-1]
    if base == ".env" or (base.endswith(".env") and not base.endswith(".env.example")):
        report("dotenv-file", label)
    if base.endswith((".pem", ".key", ".p12", ".pfx", ".jks")) or base in ("id_rsa", "id_ed25519"):
        report("secret-file", label)
    for value in sub_deny:
        if value in label:
            report(f"private-identifier(len={len(value)}) in path", label)
    for i, rx in enumerate(word_res):
        if rx.search(label):
            report(f"private-word(len={len(word_deny[i])}) in path", label)


def line_no(text, pos):
    return text.count("\n", 0, pos) + 1


def label_path(label):
    if label.startswith("git-object ") and ") " in label:
        return label.split(") ", 1)[1]
    return label


def is_config_label(label):
    path = label_path(label)
    base = path.rsplit("/", 1)[-1]
    return base.startswith(".env") or base.endswith(CONFIG_SUFFIXES)


def allowed_assignment(key, value):
    up = key.upper()
    if up in ASSIGN_ALLOW_KEYS or any(up.endswith(part) for part in ASSIGN_FILE_KEY_PARTS):
        return True
    low = value.lower()
    if any(word in low for word in ASSIGN_PLACEHOLDER_WORDS):
        return True
    if low.startswith(("test", "mock", "fake")):
        return True
    if "$" in value:
        return True
    if value.startswith(("$", "{", ":", "<", "[", "(", "http://", "https://", "/", "~", ".", "*")):
        return True
    if set(value) <= {"*", "x", "X", ".", "-", "_", "?"}:
        return True
    if len(value) < 12:
        return True
    return False


def benign_vendor_word(label, text, match):
    # NuvioWeb's minified media-http.cjs embeds the IANA MIME registry and a
    # Norwegian municipality list. One private-word denylist entry collides
    # with a MIME media type and a .no domain there; ignore only those exact
    # registry contexts (not arbitrary occurrences in the bundle).
    if "apps/nuvio2/app/services/webos/runtime/media-http.cjs" not in label:
        return False
    before = text[max(0, match.start() - 13):match.start()]
    after = text[match.end():match.end() + 12]
    if before.endswith('"application/') and (
        after.startswith('-keys"') or after.startswith('-signature"') or after.startswith('key-data"')
    ):
        return True
    if before.endswith('"') and after.startswith('.no"') and match.group(0).islower():
        return True
    return False


def scan_bytes(label, data):
    text = data.decode("utf-8", "replace")
    for name, rx in GENERIC:
        for match in rx.finditer(text):
            report(name, label, line_no(text, match.start()))
    if is_config_label(label):
        for match in EMAIL.finditer(text):
            value = match.group(0).lower()
            local, _, domain = value.partition("@")
            if domain in EMAIL_ALLOW_DOMAINS or local in EMAIL_ALLOW_LOCALS:
                continue
            if domain.endswith(ALLOW_EMAIL_SUFFIXES) or domain.startswith("example."):
                continue
            report("email-address", label, line_no(text, match.start()))
        for match in ASSIGN.finditer(text):
            key, value = match.group(1), match.group(2)
            if allowed_assignment(key, value):
                continue
            line_start = text.rfind("\n", 0, match.start()) + 1
            line_prefix = text[line_start:match.start()]
            if line_prefix.lstrip().startswith(("#", "//", "*")):
                continue
            report("secret-assignment", label, line_no(text, match.start()))
    for value in sub_deny:
        idx = text.find(value)
        if idx >= 0:
            report(f"private-identifier(len={len(value)})", label, line_no(text, idx))
    for i, rx in enumerate(word_res):
        for match in rx.finditer(text):
            if benign_vendor_word(label, text, match):
                continue
            report(f"private-word(len={len(word_deny[i])})", label, line_no(text, match.start()))
            break


def scan_git():
    objects = {}
    out = git_text("rev-list", "--objects", "--all").stdout or ""
    for line in out.splitlines():
        parts = line.split(" ", 1)
        if not parts:
            continue
        oid = parts[0]
        objects.setdefault(oid, parts[1] if len(parts) > 1 else "")
        if len(parts) > 1:
            scan_path(f"git-path {oid[:12]} {parts[1]}")
    refs = git_text("for-each-ref", "--format=%(refname)").stdout or ""
    for ref in refs.splitlines():
        scan_path(f"git-ref {ref}")
    fsck = git_text("fsck", "--full", "--no-reflogs", "--unreachable").stdout or ""
    for line in fsck.splitlines():
        match = re.match(r"unreachable \w+ ([0-9a-f]{40,64})", line)
        if match:
            objects.setdefault(match.group(1), "<unreachable>")
    if not objects:
        return
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    )
    query = "\n".join(objects.keys()).encode() + b"\n"
    blob, _ = proc.communicate(query)
    pos = 0
    while pos < len(blob):
        nl = blob.find(b"\n", pos)
        if nl < 0:
            break
        header = blob[pos:nl].decode("utf-8", "replace").split()
        pos = nl + 1
        if len(header) < 3 or header[1] == "missing":
            continue
        sha, typ, size = header[0], header[1], int(header[2])
        content = blob[pos:pos + size]
        pos += size + 1
        if typ == "tree":
            continue
        label = f"git-object {sha[:12]} ({typ})"
        if typ == "blob" and objects.get(sha):
            label += f" {objects[sha]}"
        scan_bytes(label, content)


files = []
if have_git():
    raw = git_text("ls-files", "-z").stdout or ""
    files.extend(f for f in raw.split("\0") if f)
    raw = git_text("ls-files", "-z", "--others", "--exclude-standard").stdout or ""
    files.extend(f for f in raw.split("\0") if f)
else:
    for root, dirs, names in os.walk("."):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            files.append(os.path.relpath(os.path.join(root, name), "."))

for path in sorted(set(files)):
    scan_path(path)
    try:
        with open(path, "rb") as fh:
            scan_bytes(path, fh.read())
    except OSError:
        continue

if have_git():
    scan_git()

if HIT:
    for rule, loc in findings:
        print(f"leak-sweep: HIT {rule} at {loc}")
    print(f"leak-sweep: FAIL — {HIT} finding(s)")
    sys.exit(1)
print("leak-sweep: OK — no leaks found")
PY
