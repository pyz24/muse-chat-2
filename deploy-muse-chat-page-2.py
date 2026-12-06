#!/usr/bin/env python3
"""Deploy muse-chat Worker (Chat Grup Muse 4ever) + KV namespace + secret.

Alur (mengikuti pola deploy Worker yang sudah dipakai di proyek ini):
  1. KV namespace "muse-chat": cari berdasarkan title, buat kalau belum ada.
  2. Buat script via multipart PUT (main_module + binding KV + vars).
  3. PUT secret MUSE_SECRET (dibaca dari file mode 600, TIDAK PERNAH di-print).
  4. Buat version (keep_bindings secret_text + binding KV) lalu activate.
Memakai kredensial konektor custom.cloudflare lewat dynamic surrogate,
sama seperti helper cf.py. TIDAK PERNAH mencetak nilai secret.
"""
import importlib.util
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin")
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_response_body

BASE = "https://api.cloudflare.com/client/v4"
ACCT = "0e96d5bfbc41d740b80a428e6047a3c2"
SCRIPT = "muse-chat-2"
SCRIPT_FILE = "/home/hatch/workspace/wa-pair-deploy/muse-chat-2-with-page.js"
SECRET_FILE = "/home/hatch/workspace/your_files/muse-chat-secret.txt"
NS_TITLE = "muse-chat-2"
COMPAT = "2024-09-23"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def api(method, path, body=None, ctype=None):
    # Proxy egress sering timeout sesaat; coba ulang error sementara.
    last = None
    for attempt in range(4):
        req = urllib.request.Request(BASE + path, method=method)
        if body is not None:
            req.data = body
        if ctype:
            req.add_header("Content-Type", ctype)
        add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=60) as resp:
                return resp.status, json.loads(read_response_body(resp).decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raw = read_response_body(exc).decode("utf-8", errors="replace")
            try:
                data = json.loads(raw)
            except ValueError:
                data = {"raw": raw}
            if exc.code >= 500 and attempt < 3:
                last = (exc.code, data)
            else:
                return exc.code, data
        except (urllib.error.URLError, TimeoutError) as exc:
            last = (0, {"error": str(exc)})
        if attempt < 3:
            import time
            time.sleep(5 * (attempt + 1))
    return last[0], last[1]


def fail(step, st, data):
    print(f"FAIL {step}: HTTP {st} {json.dumps(data)[:400]}")
    sys.exit(1)


spec = importlib.util.spec_from_file_location(
    "cfmod", "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin/cf.py")
cfmod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cfmod)

with open(SECRET_FILE) as fh:
    secret = fh.read().strip()
if len(secret) < 32:
    print("FAIL secret file kosong/terlalu pendek")
    sys.exit(1)

# 1. KV namespace: reuse kalau title sudah ada, buat kalau belum.
st, d = api("GET", f"/accounts/{ACCT}/storage/kv/namespaces?per_page=100")
if st != 200 or not d.get("success"):
    fail("kv-list", st, d)
ns_id = None
for ns in d.get("result", []):
    if ns.get("title") == NS_TITLE:
        ns_id = ns["id"]
        break
if not ns_id:
    st, d = api("POST", f"/accounts/{ACCT}/storage/kv/namespaces",
                json.dumps({"title": NS_TITLE}).encode(), "application/json")
    if st not in (200, 201) or not d.get("success"):
        fail("kv-create", st, d)
    ns_id = d["result"]["id"]
    print("kv namespace dibuat:", ns_id)
else:
    print("kv namespace dipakai ulang:", ns_id)

with open(SCRIPT_FILE, "rb") as fh:
    script = fh.read()

kv_binding = {"type": "kv_namespace", "name": "CHAT_KV", "namespace_id": ns_id}
metadata = {
    "main_module": "muse-chat.js",
    "compatibility_date": COMPAT,
    "vars": {"ALLOWED_ORIGIN": "https://4ever.ai.id,https://www.4ever.ai.id,https://muse-chat-2.instayul01.workers.dev"},
    "bindings": [kv_binding],
}

# 2. Buat script (versions API 404 sebelum script ada).
body, ctype = cfmod.multipart_body(metadata, "muse-chat.js", script)
st, d = api("PUT", f"/accounts/{ACCT}/workers/scripts/{SCRIPT}", body, ctype)
if st not in (200, 201) or not d.get("success"):
    fail("create-script", st, d)
print("script dibuat")

# 3. Secret posting Jirayut.
st, d = api("PUT", f"/accounts/{ACCT}/workers/scripts/{SCRIPT}/secrets",
            json.dumps({"name": "MUSE_SECRET", "text": secret, "type": "secret_text"}).encode(),
            "application/json")
if st not in (200, 201) or not d.get("success"):
    fail("secret-MUSE_SECRET", st, d)
print("secret MUSE_SECRET diset")

# 3b. Secret When + Prabowo (dibaca dari file mode 600, TIDAK PERNAH di-print).
for _sname, _sfile in (("WHEN_SECRET", "/home/hatch/workspace/your_files/muse-chat-when-secret.txt"),
                       ("PRABOWO_SECRET", "/home/hatch/workspace/your_files/muse-chat-prabowo-secret.txt")):
    with open(_sfile) as _fh:
        _stext = _fh.read().strip()
    if len(_stext) < 32:
        print(f"FAIL secret file {_sfile} kosong/terlalu pendek")
        sys.exit(1)
    st, d = api("PUT", f"/accounts/{ACCT}/workers/scripts/{SCRIPT}/secrets",
                json.dumps({"name": _sname, "text": _stext, "type": "secret_text"}).encode(),
                "application/json")
    if st not in (200, 201) or not d.get("success"):
        fail(f"secret-{_sname}", st, d)
    print(f"secret {_sname} diset")

# 4. Version + activate.
metadata_v = {
    "main_module": "muse-chat.js",
    "compatibility_date": COMPAT,
    "keep_bindings": ["secret_text"],
    "vars": {"ALLOWED_ORIGIN": "https://4ever.ai.id,https://www.4ever.ai.id,https://muse-chat-2.instayul01.workers.dev"},
    "bindings": [kv_binding],
}
body, ctype = cfmod.multipart_body(metadata_v, "muse-chat.js", script)
st, d = api("POST", f"/accounts/{ACCT}/workers/scripts/{SCRIPT}/versions", body, ctype)
if st not in (200, 201) or not d.get("success"):
    fail("deploy-version", st, d)
ver_id = d["result"]["id"]
print("version id:", ver_id)
st, d = api("POST", f"/accounts/{ACCT}/workers/scripts/{SCRIPT}/deployments",
            json.dumps({"versions": [{"version_id": ver_id, "percentage": 100}]}).encode(),
            "application/json")
if st not in (200, 201) or not d.get("success"):
    fail("activate", st, d)
print("activated")
print("KV_NAMESPACE_ID:", ns_id)
print("DONE worker live: https://muse-chat-2.instayul01.workers.dev")
