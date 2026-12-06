#!/usr/bin/env python3
"""Verifikasi room 2 TANPA join (ember join 5/IP/jam sudah habis di run
sebelumnya yang gagal karena harness lupa -d @-).
Cakupan: kirim Afis/Jirayut, pin, tugas, kick-protected, validasi, rate-limit.
Akhiri dengan bersih + mint token admin final. TIDAK PERNAH mencetak secret/token."""
import json
import os
import re
import sys
import time

sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin")
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_response_body

W = "https://muse-chat-2.instayul01.workers.dev"
ACCT = "0e96d5bfbc41d740b80a428e6047a3c2"
NS = "8d4766a2a88541f0840c1e631cf249a7"
TOKEN_FILE = "/home/hatch/workspace/your_files/muse-chat-2-afis-admin-token.txt"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

with open("/home/hatch/workspace/your_files/muse-chat-secret.txt") as fh:
    SECRET = fh.read().strip()

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def call(method, url, body=None, headers=None, pace=False):
    import subprocess
    if pace:
        time.sleep(7)
    cmd = ["curl", "-s", "-A", UA, "-X", method, "-w", "\n%{http_code}", url]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    inp = None
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", "@-"]
        inp = json.dumps(body).encode()
    last = None
    for attempt in range(3):
        try:
            r = subprocess.run(cmd, input=inp, capture_output=True, timeout=90)
            out = r.stdout.decode(errors="replace")
            raw, _, code = out.rpartition("\n")
            try:
                return int(code), json.loads(raw)
            except ValueError:
                return int(code), {"raw": raw}
        except Exception as e:
            last = e
            time.sleep(3 * (attempt + 1))
    raise last


def cf(method, path):
    import urllib.request
    import urllib.error
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4" + path, method=method)
    add_surrogate_to_request(req, "custom.cloudflare", allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener().open(req, timeout=60) as r:
            return r.status, json.loads(read_response_body(r).decode())
    except urllib.error.HTTPError as e:
        return e.code, {"raw": read_response_body(e).decode(errors="replace")}


def kv_delete(key):
    st, j = cf("DELETE", f"/accounts/{ACCT}/storage/kv/namespaces/{NS}/values/{key}")
    return st == 200 and j.get("success")


# --- kondisi awal (sudah bersih dari run sebelumnya) ---
st, j = call("GET", W + "/messages")
check("GET /messages awal kosong", st == 200 and j.get("messages") == [])

# --- mint token admin untuk tes ---
st, j = call("POST", W + "/admin/afis-token", {}, {"X-Muse-Secret": SECRET}, pace=True)
admin_tok = j.get("token", "") if isinstance(j, dict) else ""
check("POST /admin/afis-token 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", admin_tok) is not None)
ADMIN_H = {"X-Muse-Token": admin_tok}

# --- kirim ---
st, j = call("POST", W + "/send", {"from": "Afis", "text": "[tes room2b] halo dari Afis"}, ADMIN_H, pace=True)
check("POST /send Afis + token admin", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("POST", W + "/send", {"from": "Afis", "text": "tanpa token"}, None, pace=True)
check("POST /send Afis tanpa token -> 403", st == 403, str(j)[:80])
st, j = call("POST", W + "/send", {"from": "Jirayut", "text": "[tes room2b] halo dari Jirayut"},
             {"X-Muse-Secret": SECRET}, pace=True)
check("POST /send Jirayut + secret benar", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("POST", W + "/send", {"from": "Jirayut", "text": "palsu"}, None, pace=True)
check("POST /send Jirayut tanpa secret -> 403", st == 403)
st, j = call("POST", W + "/send", {"from": "When", "text": "palsu"},
             {"X-Muse-Secret": SECRET}, pace=True)
check("POST /send When pakai secret Jirayut -> 400", st == 400)

print("tunggu 25 dtk (eventual consistency KV)...")
time.sleep(25)
st, j = call("GET", W + "/messages")
senders = [m.get("from") for m in j.get("messages", [])]
check("GET /messages berisi Afis+Jirayut",
      st == 200 and senders == ["Afis", "Jirayut"], str(senders))
jirayut_id = next((m["id"] for m in j.get("messages", []) if m.get("from") == "Jirayut"), "")

# --- pin / unpin (pakai token admin Afis) ---
st, j = call("POST", W + "/pin", {"id": jirayut_id}, ADMIN_H, pace=True)
check("POST /pin pakai token admin", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("GET", W + "/pins")
check("GET /pins berisi 1", st == 200 and len(j.get("pins", [])) == 1)
st, j = call("POST", W + "/pin", {"id": jirayut_id}, None, pace=True)
check("POST /pin tanpa auth -> 403", st == 403)
st, j = call("POST", W + "/unpin", {"id": jirayut_id}, ADMIN_H, pace=True)
check("POST /unpin pakai token admin", st == 200 and j.get("ok") is True)
st, j = call("GET", W + "/pins")
check("GET /pins kosong lagi", st == 200 and j.get("pins") == [])

# --- tugas (admin semua; assignee-token diuji di run join 2c) ---
st, j = call("POST", W + "/task",
             {"to": "Jirayut", "text": "[tes room2b] posting TikTok tes",
              "platform": "TikTok", "account": "@tesroom2", "post_status": "dijadwalkan",
              "schedule": "2026-12-07T19:00", "note": "catatan tes"}, ADMIN_H, pace=True)
task_id = (j.get("task") or {}).get("id", "") if isinstance(j, dict) else ""
check("POST /task admin 200 + id", st == 200 and bool(task_id), str(j)[:120])
st, j = call("POST", W + "/task", {"to": "Jirayut", "text": "tanpa admin"},
             {"X-Muse-Secret": SECRET}, pace=True)
check("POST /task pakai secret (bukan admin) -> 403", st == 403)
st, j = call("POST", W + "/task",
             {"to": "Jirayut", "text": "platform salah", "platform": "Telegram"}, ADMIN_H, pace=True)
check("POST /task platform tidak dikenal -> 400", st == 400)
time.sleep(25)
st, j = call("GET", W + "/tasks")
check("GET /tasks berisi 1 tugas TikTok",
      st == 200 and len(j.get("tasks", [])) == 1
      and j["tasks"][0].get("platform") == "TikTok"
      and j["tasks"][0].get("post_status") == "dijadwalkan")
st, j = call("POST", W + "/task/status", {"id": task_id, "post_status": "terbit"}, ADMIN_H, pace=True)
check("POST /task/status oleh admin", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/task/done", {"id": task_id}, ADMIN_H, pace=True)
check("POST /task/done oleh admin",
      st == 200 and (j.get("task") or {}).get("status") == "done")
st, j = call("POST", W + "/task/delete", {"id": task_id}, ADMIN_H, pace=True)
check("POST /task/delete oleh admin", st == 200 and j.get("ok") is True)
time.sleep(10)
st, j = call("GET", W + "/tasks")
check("GET /tasks kosong lagi", st == 200 and j.get("tasks") == [])

# --- validasi + kick protected ---
st, j = call("POST", W + "/send", {"from": "Afis", "text": "x" * 2001}, ADMIN_H, pace=True)
check("POST /send 2001 karakter -> 400", st == 400)
st, j = call("POST", W + "/kick", {"name": "Jirayut"}, ADMIN_H, pace=True)
check("POST /kick nama protected -> 400", st == 400)
st, j = call("GET", W + "/kicked", None, ADMIN_H)
check("GET /kicked kosong", st == 200 and j.get("kicked") == [])

# --- rate limit (ember dikosongkan dulu 65 dtk, lalu 11 kiriman cepat) ---
print("tunggu 65 dtk (kosongkan ember rate-limit)...")
time.sleep(65)
codes = []
for i in range(11):
    st, j = call("POST", W + "/send", {"from": "Afis", "text": f"[tes rate] {i}"}, ADMIN_H)
    codes.append(st)
check("rate limit: 10 kiriman OK lalu 429", codes[:10] == [200] * 10 and codes[10] == 429,
      f"kode={codes}")

# --- bersih + mint token admin final ---
ok = all(kv_delete(k) for k in ("chat", "members", "pins", "kicked", "tasks"))
check("hapus key KV chat/members/pins/kicked/tasks", ok)
time.sleep(10)
st, j = call("GET", W + "/messages")
check("GET /messages bersih (0 pesan)", st == 200 and j.get("messages") == [])
st, j = call("GET", W + "/tasks")
check("GET /tasks bersih (0 tugas)", st == 200 and j.get("tasks") == [])
st, j = call("POST", W + "/admin/afis-token", {}, {"X-Muse-Secret": SECRET}, pace=True)
final_tok = j.get("token", "") if isinstance(j, dict) else ""
ok_tok = st == 200 and re.fullmatch(r"[0-9a-f]{32}", final_tok) is not None
check("POST /admin/afis-token final 200 + token 32 hex", ok_tok)
if ok_tok:
    with open(TOKEN_FILE, "w") as fh:
        fh.write(final_tok + "\n")
    os.chmod(TOKEN_FILE, 0o600)
    print("token admin final disimpan ke", TOKEN_FILE, "(mode 600)")
    FH = {"X-Muse-Token": final_tok}
    st, j = call("GET", W + "/kicked", None, FH)
    check("GET /kicked final kosong", st == 200 and j.get("kicked") == [])
    st, j = call("GET", W + "/members")
    names = sorted(m.get("name") for m in j.get("members", []))
    check("GET /members final hanya 4 nama bawaan, tanpa bocor token",
          st == 200 and names == ["Afis", "Jirayut", "Prabowo", "When"]
          and "token" not in json.dumps(j), str(names))

fails = [n for n, ok in results if not ok]
print("\nHASIL 2b:", f"{len(results) - len(fails)}/{len(results)} LULUS" +
      ((" — GAGAL: " + ",".join(fails)) if fails else " — SEMUA LULUS"))
sys.exit(1 if fails else 0)
