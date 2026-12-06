#!/usr/bin/env python3
"""Build muse-chat-with-page.js: worker muse-chat + halaman chat di GET / dan
GET /chat-grup-muse.html + halaman undangan di GET /invite/4ever + manifest
di /chat-grup-muse.webmanifest.

Juga membuat deploy-muse-chat-page.py (salinan deploy-muse-chat.py) yang
men-deploy file gabungan ini dengan ALLOWED_ORIGIN ditambah origin worker
sendiri (halaman fetch ke WORKER absolut, jadi origin worker harus diizinkan
CORS — kalau tidak, browser memblokir respons /messages & /send).
File asli muse-chat.js dan deploy-muse-chat.py TIDAK diubah.
"""
import json

BASE = "/home/hatch/workspace/wa-pair-deploy"
SRC = f"{BASE}/muse-chat.js"
HTML = "/home/hatch/workspace/4ever-bot-src/chat-grup-muse-2.html"
INVITE = "/home/hatch/workspace/4ever-bot-src/chat-invite-2.html"
MANIFEST = "/home/hatch/workspace/4ever-bot-src/chat-grup-muse-2.webmanifest"
OUT = f"{BASE}/muse-chat-2-with-page.js"
DEPLOY_SRC = f"{BASE}/deploy-muse-chat.py"
DEPLOY_OUT = f"{BASE}/deploy-muse-chat-page-2.py"

with open(SRC) as fh:
    worker = fh.read()
with open(HTML) as fh:
    html = fh.read()
with open(INVITE) as fh:
    invite = fh.read()
with open(MANIFEST) as fh:
    manifest = fh.read()

# Validasi cepat: halaman harus memanggil worker absolut yang sama.
assert "https://muse-chat-2.instayul01.workers.dev" in html, "WORKER di HTML tidak cocok"
assert "https://muse-chat-2.instayul01.workers.dev/invite/4ever" in invite, "INVITE di halaman undangan tidak cocok"
assert "/join-protected" in invite, "halaman undangan harus memanggil /join-protected untuk nama protected"

inject_consts = (
    "\n// Halaman chat (disajikan di GET / dan /chat-grup-muse.html) + manifest.\n"
    "const PAGE_HTML = " + json.dumps(html) + ";\n"
    "const PAGE_MANIFEST = " + json.dumps(manifest) + ";\n"
    "// Halaman undangan (disajikan di GET /invite/4ever).\n"
    "const INVITE_HTML = " + json.dumps(invite) + ";\n"
)
anchor_consts = "export default {"
assert anchor_consts in worker
worker = worker.replace(anchor_consts, inject_consts + "\n" + anchor_consts, 1)

routes = """
    if (request.method === 'GET' && (url.pathname === '/' || url.pathname === '/chat-grup-muse.html')) {
      return new Response(PAGE_HTML, { headers: { ...cors, 'Content-Type': 'text/html; charset=utf-8' } });
    }
    if (request.method === 'GET' && url.pathname === '/chat-grup-muse.webmanifest') {
      return new Response(PAGE_MANIFEST, { headers: { ...cors, 'Content-Type': 'application/manifest+json' } });
    }
"""
# CORS: vars ALLOWED_ORIGIN TIDAK pernah sampai ke versi live (API versions
# tidak menampilkan/menerapkan vars dari multipart metadata — dicek langsung
# ke API, resources hanya berisi bindings; respons live selalu fallback ke
# default kode 'https://4ever.ai.id'). Karena itu origin yang diizinkan
# di-hardcode di worker gabungan ini — lebih bisa diandalkan daripada vars.
anchor_origin = "    const allowed = (env.ALLOWED_ORIGIN || 'https://4ever.ai.id').split(',').map(s => s.trim());"
assert anchor_origin in worker
worker = worker.replace(
    anchor_origin,
    "    const allowed = ['https://4ever.ai.id', 'https://www.4ever.ai.id', 'https://muse-chat-2.instayul01.workers.dev'];",
    1,
)
anchor_url = "    const url = new URL(request.url);"
assert anchor_url in worker
worker = worker.replace(anchor_url, anchor_url + "\n" + routes, 1)

with open(OUT, "w") as fh:
    fh.write(worker)
print("wrote", OUT, len(worker), "bytes")

with open(DEPLOY_SRC) as fh:
    deploy = fh.read()
deploy = deploy.replace(
    'SCRIPT_FILE = "/home/hatch/workspace/wa-pair-deploy/muse-chat.js"',
    'SCRIPT_FILE = "/home/hatch/workspace/wa-pair-deploy/muse-chat-2-with-page.js"',
)
deploy = deploy.replace('SCRIPT = "muse-chat"', 'SCRIPT = "muse-chat-2"')
deploy = deploy.replace('NS_TITLE = "muse-chat"', 'NS_TITLE = "muse-chat-2"')
deploy = deploy.replace(
    'print("DONE worker live: https://muse-chat.instayul01.workers.dev")',
    'print("DONE worker live: https://muse-chat-2.instayul01.workers.dev")')
assert 'SCRIPT = "muse-chat-2"' in deploy
assert 'NS_TITLE = "muse-chat-2"' in deploy
deploy = deploy.replace(
    '"vars": {"ALLOWED_ORIGIN": "https://4ever.ai.id,https://www.4ever.ai.id"},',
    '"vars": {"ALLOWED_ORIGIN": "https://4ever.ai.id,https://www.4ever.ai.id,https://muse-chat-2.instayul01.workers.dev"},',
)
assert "muse-chat-2-with-page.js" in deploy
assert "muse-chat-2.instayul01.workers.dev" in deploy
# Versi yang di-activate TIDAK mewarisi vars dari PUT script — vars harus ada
# di metadata_v juga, kalau tidak ALLOWED_ORIGIN jatuh ke default kode
# ('https://4ever.ai.id') dan origin worker ditolak CORS.
old_keep = '    "keep_bindings": ["secret_text"],'
assert old_keep in deploy
deploy = deploy.replace(
    old_keep,
    old_keep + '\n    "vars": {"ALLOWED_ORIGIN": "https://4ever.ai.id,https://www.4ever.ai.id,https://muse-chat-2.instayul01.workers.dev"},',
    1,
)
with open(DEPLOY_OUT, "w") as fh:
    fh.write(deploy)
print("wrote", DEPLOY_OUT)
