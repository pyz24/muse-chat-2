#!/usr/bin/env python3
"""Verifikasi room 2 khusus JOIN (dijalankan setelah ember join 5/IP/jam reda,
~01:30 WIB 7 Des 2026). Cakupan: token join, join-protected, kirim pakai token
anggota, tugas oleh assignee, kick/unkick anggota, leave.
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
with open("/home/hatch/workspace/your_files/muse-chat-when-secret.txt") as fh:
    WHEN_SECRET = fh.read().strip()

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


# --- mint token admin untuk tes ---
st, j = call("POST", W + "/admin/afis-token", {}, {"X-Muse-Secret": SECRET}, pace=True)
admin_tok = j.get("token", "") if isinstance(j, dict) else ""
check("POST /admin/afis-token 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", admin_tok) is not None)
ADMIN_H = {"X-Muse-Token": admin_tok}

# --- token join (5 percobaan join, pas batas 5/IP/jam) ---
st, j = call("POST", W + "/join", {"name": "TesRuang2"})
tok2 = j.get("token", "") if isinstance(j, dict) else ""
check("POST /join TesRuang2 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", tok2) is not None, str(j)[:100])
T2_H = {"X-Muse-Token": tok2}
st, j = call("POST", W + "/join", {"name": "jirayut"})
check("POST /join nama protected huruf kecil jirayut -> 409", st == 409, str(j)[:80])
st, j = call("POST", W + "/join-protected", {"name": "when", "secret": WHEN_SECRET})
tokw = j.get("token", "") if isinstance(j, dict) else ""
check("POST /join-protected when huruf kecil + secret benar 200 + nama kanonis When",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", tokw) is not None and j.get("name") == "When", str(j)[:100])
st, j = call("POST", W + "/join-protected", {"name": "Prabowo", "secret": "salah"})
check("POST /join-protected secret salah -> 403", st == 403, str(j)[:80])

# --- kirim pakai token anggota ---
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "[tes room2c] halo dari TesRuang2"}, T2_H, pace=True)
check("POST /send TesRuang2 + token", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "token salah"},
             {"X-Muse-Token": "0" * 32}, pace=True)
check("POST /send TesRuang2 token salah -> 403", st == 403)
st, j = call("POST", W + "/send", {"from": "When", "text": "[tes room2c] halo dari When"},
             {"X-Muse-Token": tokw}, pace=True)
check("POST /send When + token join-protected", st == 200 and j.get("ok") is True, str(j)[:100])

# --- tugas oleh assignee (token TesRuang2) ---
st, j = call("POST", W + "/task",
             {"to": "TesRuang2", "text": "[tes room2c] tugas buat assignee",
              "platform": "Instagram", "account": "@tes2c", "post_status": "menunggu"}, ADMIN_H, pace=True)
task_id = (j.get("task") or {}).get("id", "") if isinstance(j, dict) else ""
check("POST /task admin 200 + id", st == 200 and bool(task_id), str(j)[:120])
st, j = call("POST", W + "/task/status", {"id": task_id, "post_status": "dijadwalkan"}, T2_H, pace=True)
check("POST /task/status oleh assignee", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("POST", W + "/task/done", {"id": task_id}, T2_H, pace=True)
check("POST /task/done oleh assignee",
      st == 200 and (j.get("task") or {}).get("status") == "done", str(j)[:100])
st, j = call("POST", W + "/task/delete", {"id": task_id}, ADMIN_H, pace=True)
check("POST /task/delete oleh admin", st == 200 and j.get("ok") is True)

# --- kick / unkick anggota ---
st, j = call("POST", W + "/kick", {"name": "TesRuang2"}, ADMIN_H, pace=True)
check("POST /kick TesRuang2 oleh admin", st == 200 and j.get("ok") is True, str(j)[:100])
st, j = call("GET", W + "/kicked", None, ADMIN_H)
check("GET /kicked berisi TesRuang2",
      st == 200 and "TesRuang2" in (j.get("kicked") or []), str(j)[:100])
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "sudah di-kick"}, T2_H, pace=True)
check("POST /send anggota di-kick -> 403", st == 403)
st, j = call("POST", W + "/unkick", {"name": "TesRuang2"}, ADMIN_H, pace=True)
check("POST /unkick TesRuang2 oleh admin", st == 200 and j.get("ok") is True)
# Kick MENGHAPUS keanggotaan; unkick hanya mencabut larangan — token lama
# mati, anggota harus gabung lagi dengan token baru (bukan bug, desain).
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "[tes room2c] sesudah unkick tanpa gabung ulang"}, T2_H, pace=True)
check("POST /send sesudah unkick tanpa gabung ulang -> 403", st == 403)
st, j = call("POST", W + "/join", {"name": "TesRuang2"})
tok2b = j.get("token", "") if isinstance(j, dict) else ""
check("POST /join TesRuang2 lagi sesudah unkick 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", tok2b) is not None, str(j)[:100])
T2B_H = {"X-Muse-Token": tok2b}
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "[tes room2c] kembali sesudah gabung ulang"}, T2B_H, pace=True)
check("POST /send sesudah gabung ulang 200", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/leave", {"name": "TesRuang2"}, T2B_H, pace=True)
check("POST /leave TesRuang2", st == 200 and j.get("ok") is True, str(j)[:80])
st, j = call("POST", W + "/leave", {"name": "When"}, {"X-Muse-Token": tokw}, pace=True)
check("POST /leave When", st == 200 and j.get("ok") is True, str(j)[:80])

# --- bersih + mint token admin final ---
ok = all(kv_delete(k) for k in ("chat", "members", "pins", "kicked", "tasks"))
check("hapus key KV chat/members/pins/kicked/tasks", ok)
time.sleep(10)
st, j = call("GET", W + "/messages")
check("GET /messages bersih (0 pesan)", st == 200 and j.get("messages") == [])
st, j = call("GET", W + "/tasks")
check("GET /tasks bersih (0 tugas)", st == 200 and j.get("tasks") == [])
st, j = call("GET", W + "/members")
names = sorted(m.get("name") for m in j.get("members", []))
check("GET /members bersih (hanya 4 nama bawaan)",
      st == 200 and names == ["Afis", "Jirayut", "Prabowo", "When"], str(names))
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

fails = [n for n, ok in results if not ok]
print("\nHASIL 2c:", f"{len(results) - len(fails)}/{len(results)} LULUS" +
      ((" — GAGAL: " + ",".join(fails)) if fails else " — SEMUA LULUS"))
sys.exit(1 if fails else 0)
