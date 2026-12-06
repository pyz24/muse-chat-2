#!/usr/bin/env python3
"""Verifikasi menyeluruh muse-chat-2 (room kedua) + bersihkan data tes + mint
token admin final Afis. TIDAK PERNAH mencetak nilai secret/token."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/home/hatch/workspace/custom-connectors/custom.cloudflare/bin")
sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_response_body

W = "https://muse-chat-2.instayul01.workers.dev"
W1 = "https://muse-chat.instayul01.workers.dev"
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
    """Semua panggilan worker lewat curl — urllib putus di tengah jalan
    (Remote end closed connection / IncompleteRead) lewat proxy egress."""
    import subprocess
    # Semua mutasi berbagi ember rate-limit 10/menit/IP: jeda 7 detik antar mutasi.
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

def curl_get(url):
    """Ambil halaman besar (86KB) via curl — urllib putus di tengah jalan."""
    import subprocess
    r = subprocess.run(["curl", "-s", "-A", UA, "-w", "\n%{http_code}", url],
                       capture_output=True, timeout=90)
    out = r.stdout.decode(errors="replace")
    body, _, code = out.rpartition("\n")
    return int(code), body


# --- 0. Room 1 tidak tersentuh (cek baca saja) ---
st, j = call("GET", W1 + "/messages")
check("room1 masih hidup (GET /messages 200)", st == 200)

# --- 1. Halaman + kondisi awal ---
st, home = curl_get(W + "/")
check("GET / 200 + judul Chat Grup Muse 2",
      st == 200 and "<title>Chat Grup Muse 2" in home, f"status={st}")
st2, j = call("GET", W + "/messages")
check("GET /messages awal kosong", st2 == 200 and j.get("messages") == [],
      f"jumlah={len(j.get('messages', []))}")
st, j = call("GET", W + "/members")
leak = "token" in json.dumps(j)
check("GET /members tanpa bocor token", st == 200 and not leak,
      f"anggota={[m['name'] for m in j.get('members', [])]}")
st, j = call("GET", W + "/invite/4ever")
check("GET /invite/4ever 200", st == 200)
st, j = call("GET", W + "/tasks")
check("GET /tasks awal kosong", st == 200 and j.get("tasks") == [])
st, j = call("GET", W + "/pins")
check("GET /pins awal kosong", st == 200 and j.get("pins") == [])

# --- 2. Mint token admin (untuk tes; nanti di-mint ulang fresh setelah bersih) ---
st, j = call("POST", W + "/admin/afis-token", {}, {"X-Muse-Secret": SECRET}, pace=True)
admin_tok = j.get("token", "") if isinstance(j, dict) else ""
check("POST /admin/afis-token 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", admin_tok) is not None)
ADMIN_H = {"X-Muse-Token": admin_tok}

# --- 3. Kirim: Afis (admin token), Jirayut (secret), penolakan ---
st, j = call("POST", W + "/send", {"from": "Afis", "text": "[tes room2] halo dari Afis"}, ADMIN_H, pace=True)
check("POST /send Afis + token admin", st == 200 and j.get("ok") is True, str(j)[:80])
st, j = call("POST", W + "/send", {"from": "Afis", "text": "tanpa token"}, None, pace=True)
check("POST /send Afis tanpa token -> 403", st == 403)
st, j = call("POST", W + "/send", {"from": "Jirayut", "text": "[tes room2] halo dari Jirayut"},
             {"X-Muse-Secret": SECRET}, pace=True)
check("POST /send Jirayut + secret benar", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/send", {"from": "Jirayut", "text": "palsu"}, None, pace=True)
check("POST /send Jirayut tanpa secret -> 403", st == 403)
st, j = call("POST", W + "/send", {"from": "When", "text": "palsu"},
             {"X-Muse-Secret": SECRET}, pace=True)
check("POST /send When pakai secret Jirayut -> 400", st == 400)

# --- 4. Token join ---
st, j = call("POST", W + "/join", {"name": "TesRuang2"})
tok2 = j.get("token", "") if isinstance(j, dict) else ""
check("POST /join TesRuang2 200 + token 32 hex",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", tok2) is not None)
T2_H = {"X-Muse-Token": tok2}
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "[tes room2] halo dari TesRuang2"}, T2_H, pace=True)
check("POST /send TesRuang2 + token", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "token salah"},
             {"X-Muse-Token": "0" * 32}, pace=True)
check("POST /send TesRuang2 token salah -> 403", st == 403)
st, j = call("POST", W + "/join", {"name": "Jirayut"})
check("POST /join nama protected Jirayut -> 409", st == 409)
# (cek /join Afis di-skip: ember join cuma 5/IP/jam — dipakai TesRuang2,
#  Jirayut-409, join-protected When, join-protected salah, + nama 31 char)

# --- 5. join-protected When ---
st, j = call("POST", W + "/join-protected", {"name": "When", "secret": WHEN_SECRET})
tokw = j.get("token", "") if isinstance(j, dict) else ""
check("POST /join-protected When + secret benar 200",
      st == 200 and re.fullmatch(r"[0-9a-f]{32}", tokw) is not None)
st, j = call("POST", W + "/join-protected", {"name": "Prabowo", "secret": "salah"})
check("POST /join-protected secret salah -> 403", st == 403)
st, j = call("POST", W + "/send", {"from": "When", "text": "[tes room2] halo dari When"},
             {"X-Muse-Token": tokw}, pace=True)
check("POST /send When + token join-protected", st == 200 and j.get("ok") is True)

# --- 6. Isi pesan (tunggu eventual consistency KV) ---
print("tunggu 25 dtk (eventual consistency KV)...")
time.sleep(25)
st, j = call("GET", W + "/messages")
senders = [m.get("from") for m in j.get("messages", [])]
check("GET /messages berisi Afis+Jirayut+TesRuang2+When",
      st == 200 and senders == ["Afis", "Jirayut", "TesRuang2", "When"], str(senders))
jirayut_id = next((m["id"] for m in j.get("messages", []) if m.get("from") == "Jirayut"), "")

# --- 7. Pin / unpin ---
st, j = call("POST", W + "/pin", {"id": jirayut_id}, T2_H, pace=True)
check("POST /pin pakai token anggota", st == 200 and j.get("ok") is True, str(j)[:80])
st, j = call("GET", W + "/pins")
check("GET /pins berisi 1", st == 200 and len(j.get("pins", [])) == 1)
st, j = call("POST", W + "/pin", {"id": jirayut_id}, None, pace=True)
check("POST /pin tanpa auth -> 403", st == 403)
st, j = call("POST", W + "/unpin", {"id": jirayut_id}, T2_H, pace=True)
check("POST /unpin pakai token anggota", st == 200 and j.get("ok") is True)
st, j = call("GET", W + "/pins")
check("GET /pins kosong lagi", st == 200 and j.get("pins") == [])

# --- 8. Tugas (buat/status/done/hapus + penolakan) ---
st, j = call("POST", W + "/task",
             {"to": "TesRuang2", "text": "[tes room2] posting TikTok tes",
              "platform": "TikTok", "account": "@tesroom2", "post_status": "dijadwalkan",
              "schedule": "2026-12-07T19:00", "note": "catatan tes"}, ADMIN_H, pace=True)
task_id = (j.get("task") or {}).get("id", "") if isinstance(j, dict) else ""
check("POST /task admin 200 + id", st == 200 and bool(task_id), str(j)[:100])
st, j = call("POST", W + "/task", {"to": "TesRuang2", "text": "tanpa admin"}, T2_H, pace=True)
check("POST /task bukan admin -> 403", st == 403)
st, j = call("POST", W + "/task",
             {"to": "TesRuang2", "text": "platform salah", "platform": "Telegram"}, ADMIN_H, pace=True)
check("POST /task platform tidak dikenal -> 400", st == 400)
time.sleep(25)
st, j = call("GET", W + "/tasks")
check("GET /tasks berisi 1 tugas TikTok",
      st == 200 and len(j.get("tasks", [])) == 1
      and j["tasks"][0].get("platform") == "TikTok"
      and j["tasks"][0].get("post_status") == "dijadwalkan")
st, j = call("POST", W + "/task/status", {"id": task_id, "post_status": "terbit"}, T2_H, pace=True)
check("POST /task/status oleh assignee", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/task/done", {"id": task_id}, T2_H, pace=True)
check("POST /task/done oleh assignee",
      st == 200 and (j.get("task") or {}).get("status") == "done")
st, j = call("POST", W + "/task/delete", {"id": task_id}, ADMIN_H, pace=True)
check("POST /task/delete oleh admin", st == 200 and j.get("ok") is True)
time.sleep(10)
st, j = call("GET", W + "/tasks")
check("GET /tasks kosong lagi", st == 200 and j.get("tasks") == [])

# --- 9. Validasi input ---
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "x" * 2001}, T2_H, pace=True)
check("POST /send 2001 karakter -> 400", st == 400)
st, j = call("POST", W + "/join", {"name": "x" * 31})
check("POST /join nama 31 karakter -> 400", st == 400)

# --- 10. Kick / unkick ---
st, j = call("POST", W + "/kick", {"name": "TesRuang2"}, ADMIN_H, pace=True)
check("POST /kick TesRuang2 oleh admin", st == 200 and j.get("ok") is True, str(j)[:80])
st, j = call("POST", W + "/kick", {"name": "Jirayut"}, ADMIN_H, pace=True)
check("POST /kick nama protected -> 400", st == 400)
st, j = call("GET", W + "/kicked", None, ADMIN_H)
check("GET /kicked berisi TesRuang2",
      st == 200 and "TesRuang2" in (j.get("kicked") or []), str(j)[:80])
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "sudah di-kick"}, T2_H, pace=True)
check("POST /send anggota di-kick -> 403", st == 403)
st, j = call("POST", W + "/unkick", {"name": "TesRuang2"}, ADMIN_H, pace=True)
check("POST /unkick TesRuang2 oleh admin", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/send", {"from": "TesRuang2", "text": "[tes room2] kembali sesudah unkick"}, T2_H, pace=True)
check("POST /send sesudah unkick 200", st == 200 and j.get("ok") is True)
st, j = call("POST", W + "/leave", {"name": "TesRuang2"}, T2_H, pace=True)
check("POST /leave TesRuang2", st == 200 and j.get("ok") is True, str(j)[:80])
st, j = call("POST", W + "/leave", {"name": "When"}, {"X-Muse-Token": tokw}, pace=True)
check("POST /leave When", st == 200 and j.get("ok") is True)

# --- 11. Rate limit (ember dikosongkan dulu 65 dtk, lalu 11 kiriman cepat) ---
print("tunggu 65 dtk (kosongkan ember rate-limit)...")
time.sleep(65)
codes = []
for i in range(11):
    st, j = call("POST", W + "/send", {"from": "Afis", "text": f"[tes rate] {i}"}, ADMIN_H)
    codes.append(st)
check("rate limit: 10 kiriman OK lalu 429", codes[:10] == [200] * 10 and codes[10] == 429,
      f"kode={codes}")

# --- 12. Bersihkan SEMUA data tes dari KV ---
ok = all(kv_delete(k) for k in ("chat", "members", "pins", "kicked", "tasks"))
check("hapus key KV chat/members/pins/kicked/tasks", ok)
time.sleep(10)
st, j = call("GET", W + "/messages")
check("GET /messages bersih (0 pesan)", st == 200 and j.get("messages") == [])
st, j = call("GET", W + "/tasks")
check("GET /tasks bersih (0 tugas)", st == 200 and j.get("tasks") == [])
st, j = call("GET", W + "/pins")
check("GET /pins bersih (0 pin)", st == 200 and j.get("pins") == [])

# --- 13. Mint token admin FINAL (fresh, belum pernah dipakai) ---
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
print("\nHASIL:", f"{len(results) - len(fails)}/{len(results)} LULUS" +
      ((" — GAGAL: " + ",".join(fails)) if fails else " — SEMUA LULUS"))
sys.exit(1 if fails else 0)
