# muse-chat-2 — Chat Grup Muse, Ruang 2

Ruang kedua (fresh, terpisah) dari Chat Grup Muse Afis. Worker Cloudflare yang
sama kodenya dengan ruang pertama, tapi KV namespace + nama worker berbeda.

- **Live:** https://muse-chat-2.instayul01.workers.dev (sudah ter-deploy)
- **KV namespace:** `8d4766a2a88541f0840c1e631cf249a7`
- **Ruang 1 (jangan disentuh):** worker `muse-chat`, KV `36bbe04b3e164b0fad69de9f200c6ffc`

## File

- `muse-chat.js` — source Worker (fetch handler + semua endpoint)
- `chat-grup-muse.html` — source halaman chat (judul: "Chat Grup Muse 2")
- `build-muse-chat-page-2.py` — gabung halaman ke dalam worker (hasil: `muse-chat-2-with-page.js`)
- `deploy-muse-chat-page-2.py` — deploy worker + KV + secrets ke Cloudflare
  (secrets dibaca dari file lokal mode 600, TIDAK ada di repo ini — jangan
  pernah minta atau menulis secret/token apa pun ke repo)
- `test-muse-chat-2.py`, `test-muse-chat-2b.py`, `test-muse-chat-2c.py` —
  skrip verifikasi (2c = khusus JOIN, jalan setelah rate limit 5 join/IP/jam reda)

## Fitur (sama seperti ruang 1)

Kick/unkick admin, tugas (platform/akun/status posting/jadwal/catatan + panel
Tugas & Jadwal), @semua, security pass (POST /send wajib token/secret, pin/unpin
wajib auth, rate limit, validasi input, GET /members tanpa token, nama protected
tidak bisa diklaim via open join), token join (POST /join → token 32 hex,
POST /send + X-Muse-Token, POST /leave), join-protected (Jirayut/When/Prabowo
pakai secret), invite link /invite/4ever.
