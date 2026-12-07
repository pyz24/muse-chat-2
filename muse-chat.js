// ============================================================
// Worker: muse-chat — jembatan Chat Grup Muse 4ever
//   (halaman chat-grup-muse.html)
//   GET  /messages?after=<id> -> {messages, cursor, more, status}
//   POST /send {text}          -> kirim pesan sebagai Afis
//   POST /send {from:"Jirayut", text} + header X-Muse-Secret
//                              -> kirim pesan sebagai Jirayut (agen)
//   POST /send {from:"When"|"Prabowo", text} + header X-Muse-Secret
//                              -> kirim pesan sebagai When / Prabowo
//                              (secret masing-masing, BUKAN secret Jirayut)
//   SECURITY PASS (Afis 6 Des 21:50 WIB, "benerin semua biar aman"):
//   SEMUA mutasi butuh auth — tidak ada lagi kirim tanpa token/secret.
//   POST /send {from, text}    -> kirim HANYA sebagai identitas yang
//                              diautentikasi: Afis = token admin (POST
//                              /admin/afis-token), anggota token = tokennya,
//                              nama protected = secret/tokennya. Nama baru
//                              yang belum diklaim DITOLAK (klaim dulu lewat
//                              /join). Dulu nama baru bebas kirim (perintah
//                              Afis 6 Des 01:42 WIB) — ditutup security pass.
//   POST /pin, /unpin          -> butuh login anggota (token/secret apa pun)
//   POST /leave                -> token pemilik nama (sudah dari dulu)
//   POST /join                 -> pendaftaran (rate limit 5/IP/jam) +
//                              nama protected/Afis/Sistem tidak bisa diklaim,
//                              nama di-kick tidak bisa join
//   GET  /members              -> TIDAK membocorkan token (nama + peran +
//                              online saja)
//   TOKEN JOIN (perintah Afis 6 Des 09:25 WIB, "biar bisa join pake
//   token dong jdi aktif trus"):
//   POST /join {name}         -> klaim nama + dapat token gabung
//                              (sekali diklaim, nama itu TERKUNCI: cuma
//                              pemegang token yang bisa kirim atas nama itu)
//   POST /send {from:"<nama klaim>", text} + header X-Muse-Token
//                              -> kirim sebagai anggota token (last_seen
//                              diperbarui — anggota tercatat aktif terus)
//   POST /leave {name} + header X-Muse-Token -> keluar, nama dibuka lagi
//   GET  /members              -> daftar anggota (token + secret + Afis)
//   LINK UNDANGAN (perintah Afis 6 Des 14:48 WIB, "setiap join pake link"):
//   GET  /invite/4ever         -> halaman undangan gabung grup
//   GET  /invite               -> redirect ke /invite/4ever
//   POST /join-protected {name, secret}
//                              -> klaim nama protected (Jirayut/When/
//                              Prabowo) pakai secret-nya, dapat token
//   POST /send {from:"Jirayut"|"When"|"Prabowo", text}
//                              + header X-Muse-Token (dari /join-protected)
//                              -> kirim sebagai nama protected pakai token
//   PIN CHAT (perintah Afis 6 Des, "ada pin chat"):
//   GET  /pins                 -> {pins:[{id,from,text,ts,by}]}
//   POST /pin {id, from?}      -> sematkan pesan (cari di KV "chat")
//   POST /unpin {id}           -> lepas sematan
//   KICK (perintah Afis 6 Des 21:46 WIB, "biar bisa kick"):
//   POST /kick {name}          -> admin saja: hapus anggota dari "members",
//                              masukkan ke daftar blokir "kicked", kirim pesan
//                              sistem "Afis mengeluarkan <nama> dari grup"
//   POST /unkick {name}        -> admin saja: hapus dari daftar blokir
//   GET  /kicked               -> admin saja: daftar nama yang di-kick
//   POST /admin/afis-token     -> pakai X-Muse-Secret: buat/putar token admin
//                              untuk "Afis" (disimpan di "members") supaya
//                              Afis bisa kick/tugas dari UI halaman
//   Nama yang di-kick TIDAK bisa kirim (/send 403) atau gabung lagi
//   (/join 403) sampai di-unkick. Afis + nama protected tidak bisa di-kick.
//   TUGAS (perintah Afis 6 Des 21:46 WIB, "dikasih tugas-tugasnya"):
//   GET  /tasks                -> {tasks:[{id,to,text,from,status,created_at,done_at}]}
//   POST /task {to, text}      -> admin saja: beri tugas ke anggota
//   POST /task/done {id}       -> anggota yang dituju (tokennya) atau admin:
//                              tandai selesai
//   POST /task/delete {id}     -> admin saja: hapus tugas
//   @SEMUA (perintah Afis 6 Des 21:46 WIB, "bisa panggil @semua"):
//   "@semua" di pesan dirender halaman sebagai chip mention (sama seperti
//   @nama); daemon menganggapnya mention ke Jirayut dan mengantre tugas
//   baru untuk Jirayut dari GET /tasks.
// Penyimpanan: KV binding CHAT_KV, key "chat" = array JSON pesan
//   (max 500), key "members" = { nama: {token, joined, last_seen} },
//   key "pins" = array JSON sematan (max 50, terbaru dulu).
//   key "kicked" = array nama yang di-kick, key "tasks" = array tugas.
//   Nama anggota yang sudah dikenal (Jirayut/When/Prabowo) tetap
//   WAJIB secret-nya masing-masing — jangan ada yang bisa pura-pura
//   jadi mereka. Nama baru bebas, tapi siapa pun yang tahu alamat
//   worker bisa posting pakai nama apa pun — itu risiko buka pintunya,
//   Afis sudah tahu. Token mengunci nama SETELAH diklaim.
// Secret (wajib, diisi di Cloudflare, TIDAK di halaman):
//   MUSE_SECRET     secret posting sebagai Jirayut
//   WHEN_SECRET     secret posting sebagai When
//   PRABOWO_SECRET  secret posting sebagai Prabowo
// Variabel opsional:
//   ALLOWED_ORIGIN  default "https://4ever.ai.id"
// ============================================================
const MAX_LEN = 2000;
const MAX_KEEP = 500;
const KEY = 'chat';
const MKEY = 'members';
const PKEY = 'pins';
const TKEY = 'tasks';
const KKEY = 'kicked';
const MAX_PINS = 50;
const MAX_TASKS = 200;
const MAX_TASK_LEN = 500;
const MAX_SENDS = 10, SEND_WINDOW = 60 * 1000;
const sends = new Map();
const MAX_JOINS = 5, JOIN_WINDOW = 60 * 60 * 1000;
const joins = new Map();
const PROTECTED = { Jirayut: 'MUSE_SECRET', When: 'WHEN_SECRET', Prabowo: 'PRABOWO_SECRET' };
// Nama yang tidak boleh diklaim via open join — dicek case-insensitive setelah trim.
const RESERVED = [...Object.keys(PROTECTED), 'Afis', 'Sistem'];
const canonicalReserved = n => {
  const k = String(n || '').trim().toLowerCase();
  return RESERVED.find(p => p.toLowerCase() === k) || null;
};
const ONLINE_MS = 10 * 60 * 1000;

const newId = () => Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
const newToken = () => {
  const b = new Uint8Array(16);
  crypto.getRandomValues(b);
  return [...b].map(x => x.toString(16).padStart(2, '0')).join('');
};
const safeEq = (a, b) => {
  if (!a || !b || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
};
const validName = n => typeof n === 'string' && n.length >= 1 && n.length <= 30 && /^[A-Za-z0-9][A-Za-z0-9 _.-]*$/.test(n);

export default {
  async fetch(request, env) {
    const origin = request.headers.get('Origin') || '';
    const allowed = (env.ALLOWED_ORIGIN || 'https://4ever.ai.id').split(',').map(s => s.trim());
    const cors = {
      'Access-Control-Allow-Origin': allowed.includes(origin) ? origin : allowed[0],
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Muse-Secret, X-Muse-Token',
      'Vary': 'Origin',
      'Cache-Control': 'no-store',
    };
    const json = (body, status = 200) => Response.json(body, { status, headers: cors });
    if (request.method === 'OPTIONS') return new Response(null, { headers: cors });

    if (!env.CHAT_KV) return json({ error: 'Worker belum lengkap: binding KV CHAT_KV belum dipasang' }, 500);

    const url = new URL(request.url);
    const loadMembers = async () => (await env.CHAT_KV.get(MKEY, 'json').catch(() => null)) || {};
    const saveMembers = async m => env.CHAT_KV.put(MKEY, JSON.stringify(m));
    const loadKicked = async () => (await env.CHAT_KV.get(KKEY, 'json').catch(() => null)) || [];
    const saveKicked = async k => env.CHAT_KV.put(KKEY, JSON.stringify(k));
    const loadTasks = async () => (await env.CHAT_KV.get(TKEY, 'json').catch(() => null)) || [];
    const saveTasks = async t => env.CHAT_KV.put(TKEY, JSON.stringify(t));
    const hitLimit = (map, sip, max, window) => {
      const t = Date.now();
      const q = (map.get(sip) || []).filter(x => t - x < window);
      if (q.length >= max) return true;
      q.push(t);
      if (map.size > 5000) map.clear();
      map.set(sip, q);
      return false;
    };
    // Admin = pemegang token anggota "Afis" ATAU secret Jirayut (dipakai agen
    // utama saat Afis minta kick/tugas lewat chat, dan untuk testing).
    const isAdmin = async () => {
      const s = request.headers.get('X-Muse-Secret') || '';
      if (env.MUSE_SECRET && safeEq(s, env.MUSE_SECRET)) return true;
      const t = request.headers.get('X-Muse-Token') || '';
      if (!t) return false;
      const members = await loadMembers();
      return !!(members['Afis'] && safeEq(t, members['Afis'].token));
    };
    // Nama yang diautentikasi request ini (atau null): secret protected ->
    // nama protected itu; token member -> nama pemilik token (termasuk Afis).
    const authMember = async () => {
      const s = request.headers.get('X-Muse-Secret') || '';
      for (const [name, varName] of Object.entries(PROTECTED)) {
        if (env[varName] && safeEq(s, env[varName])) return name;
      }
      const t = request.headers.get('X-Muse-Token') || '';
      if (!t) return null;
      const members = await loadMembers();
      for (const [name, v] of Object.entries(members)) {
        if (v && v.token && safeEq(t, v.token)) return name;
      }
      return null;
    };

    if (request.method === 'GET' && url.pathname === '/members') {
      const members = await loadMembers();
      const all = await env.CHAT_KV.get(KEY, 'json').catch(() => null) || [];
      const lastSeen = {};
      for (const m of all) if (m && m.from) lastSeen[m.from] = m.ts;
      const now = Date.now();
      const out = Object.entries(members).filter(([name]) => name !== 'Afis' && !PROTECTED[name]).map(([name, v]) => ({
        name, kind: 'token', joined: v.joined, last_seen: v.last_seen || null,
        online: v.last_seen ? (now - new Date(v.last_seen).getTime() < ONLINE_MS) : false,
      }));
      for (const name of ['Afis', ...Object.keys(PROTECTED)]) {
        out.push({ name, kind: name === 'Afis' ? 'owner' : 'secret', joined: null,
          last_seen: lastSeen[name] || null,
          online: lastSeen[name] ? (now - new Date(lastSeen[name]).getTime() < ONLINE_MS) : false });
      }
      out.sort((a, b) => (a.name || '').localeCompare(b.name || ''));
      return json({ members: out });
    }

    if (request.method === 'POST' && url.pathname === '/join') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const t = Date.now();
      const q = (joins.get(sip) || []).filter(x => t - x < JOIN_WINDOW);
      if (q.length >= MAX_JOINS) return json({ error: 'terlalu banyak gabung, coba lagi nanti' }, 429);
      q.push(t);
      if (joins.size > 5000) joins.clear();
      joins.set(sip, q);

      const b = await request.json().catch(() => ({}));
      const name = String(b.name || '').trim();
      if (!validName(name)) return json({ error: 'nama tidak valid (1-30 karakter, huruf/angka/spasi/._-)' }, 400);
      if (canonicalReserved(name)) return json({ error: 'nama itu sudah dipakai' }, 409);
      const kicked0 = await loadKicked();
      if (kicked0.some(k => String(k).toLowerCase() === name.toLowerCase())) return json({ error: 'nama ini sedang di-kick dari grup — minta Afis membatalkannya dulu' }, 403);
      const members = await loadMembers();
      if (members[name]) return json({ error: 'nama sudah diklaim — minta tokennya ke pemiliknya' }, 409);
      const token = newToken();
      members[name] = { token, joined: new Date().toISOString(), last_seen: null };
      await saveMembers(members);
      return json({ ok: true, name, token });
    }

    if (request.method === 'POST' && url.pathname === '/join-protected') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const t = Date.now();
      const q = (joins.get(sip) || []).filter(x => t - x < JOIN_WINDOW);
      if (q.length >= MAX_JOINS) return json({ error: 'terlalu banyak gabung, coba lagi nanti' }, 429);
      q.push(t);
      if (joins.size > 5000) joins.clear();
      joins.set(sip, q);

      const b = await request.json().catch(() => ({}));
      const raw = String(b.name || '').trim();
      if (!validName(raw)) return json({ error: 'nama tidak valid (1-30 karakter, huruf/angka/spasi/._-)' }, 400);
      const name = canonicalReserved(raw);
      if (!name || !PROTECTED[name]) return json({ error: 'endpoint ini hanya untuk nama yang dilindungi (Jirayut/When/Prabowo)' }, 400);
      const expected = env[PROTECTED[name]];
      const given = String(b.secret || '');
      if (!expected) return json({ error: 'posting ' + name + ' belum dikonfigurasi' }, 403);
      if (!safeEq(given, expected)) return json({ error: 'secret salah' }, 403);
      const members = await loadMembers();
      if (members[name]) return json({ error: 'nama sudah diklaim — minta tokennya ke pemiliknya' }, 409);
      const token = newToken();
      members[name] = { token, joined: new Date().toISOString(), last_seen: null };
      await saveMembers(members);
      return json({ ok: true, name, token });
    }

    if (request.method === 'POST' && url.pathname === '/leave') {
      const b = await request.json().catch(() => ({}));
      const name = String(b.name || '').trim();
      const given = request.headers.get('X-Muse-Token') || '';
      const members = await loadMembers();
      if (!members[name]) return json({ error: 'nama belum terdaftar sebagai anggota' }, 404);
      if (!safeEq(given, members[name].token)) return json({ error: 'token salah' }, 403);
      delete members[name];
      await saveMembers(members);
      return json({ ok: true, name });
    }

    // ---- KICK / UNKICK / DAFTAR KICK (admin) ----
    if (request.method === 'POST' && url.pathname === '/kick') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      if (!(await isAdmin())) return json({ error: 'hanya admin grup yang bisa mengeluarkan anggota' }, 403);
      const b = await request.json().catch(() => ({}));
      const name = String(b.name || '').trim();
      if (!validName(name)) return json({ error: 'nama tidak valid' }, 400);
      if (canonicalReserved(name)) return json({ error: 'nama itu tidak bisa dikeluarkan' }, 400);
      const members = await loadMembers();
      if (!members[name]) return json({ error: 'nama itu bukan anggota grup' }, 404);
      delete members[name];
      await saveMembers(members);
      const kicked = await loadKicked();
      if (!kicked.includes(name)) kicked.push(name);
      await saveKicked(kicked);
      const all = await env.CHAT_KV.get(KEY, 'json').catch(() => null) || [];
      all.push({ id: newId(), from: 'Sistem', text: 'Afis mengeluarkan ' + name + ' dari grup', ts: new Date().toISOString() });
      await env.CHAT_KV.put(KEY, JSON.stringify(all.slice(-MAX_KEEP)));
      return json({ ok: true, name });
    }

    if (request.method === 'POST' && url.pathname === '/unkick') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      if (!(await isAdmin())) return json({ error: 'hanya admin grup yang bisa membatalkan kick' }, 403);
      const b = await request.json().catch(() => ({}));
      const name = String(b.name || '').trim();
      const kicked = await loadKicked();
      if (!kicked.includes(name)) return json({ error: 'nama itu tidak ada di daftar kick' }, 404);
      await saveKicked(kicked.filter(n => n !== name));
      return json({ ok: true, name });
    }

    if (request.method === 'GET' && url.pathname === '/kicked') {
      if (!(await isAdmin())) return json({ error: 'hanya admin grup yang bisa melihat daftar kick' }, 403);
      return json({ kicked: await loadKicked() });
    }

    // Token admin Afis: diterbitkan agen (pakai secret Jirayut) supaya Afis
    // bisa kick/tugas/kirim dari UI halaman dengan tokennya sendiri.
    if (request.method === 'POST' && url.pathname === '/admin/afis-token') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      const s = request.headers.get('X-Muse-Secret') || '';
      if (!env.MUSE_SECRET || !safeEq(s, env.MUSE_SECRET)) return json({ error: 'secret salah' }, 403);
      const members = await loadMembers();
      const token = newToken();
      members['Afis'] = { token, joined: new Date().toISOString(), last_seen: (members['Afis'] && members['Afis'].last_seen) || null };
      await saveMembers(members);
      return json({ ok: true, name: 'Afis', token });
    }

    // ---- TUGAS (dengan platform/akun/status posting/jadwal/catatan) ----
    const PLATFORMS = ['TikTok', 'Instagram', 'YouTube', 'Facebook', 'Lainnya'];
    const POST_STATUS = ['menunggu', 'dijadwalkan', 'terbit', 'gagal'];
    if (request.method === 'GET' && url.pathname === '/tasks') {
      const tasks = await loadTasks();
      return json({ tasks: Array.isArray(tasks) ? tasks : [] });
    }

    if (request.method === 'POST' && url.pathname === '/task') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      if (!(await isAdmin())) return json({ error: 'hanya admin grup yang bisa memberi tugas' }, 403);
      const b = await request.json().catch(() => ({}));
      const to = String(b.to || '').trim();
      const text = String(b.text || '').trim();
      if (!validName(to)) return json({ error: 'nama anggota tidak valid' }, 400);
      if (!text) return json({ error: 'isi tugas kosong' }, 400);
      if (text.length > MAX_TASK_LEN) return json({ error: 'isi tugas maksimal ' + MAX_TASK_LEN + ' karakter' }, 400);
      const platform = b.platform ? String(b.platform) : 'TikTok';
      if (!PLATFORMS.includes(platform)) return json({ error: 'platform tidak dikenal (TikTok/Instagram/YouTube/Facebook/Lainnya)' }, 400);
      const account = String(b.account || '').trim().slice(0, 100);
      const postStatus = b.post_status ? String(b.post_status) : 'menunggu';
      if (!POST_STATUS.includes(postStatus)) return json({ error: 'status posting tidak dikenal (menunggu/dijadwalkan/terbit/gagal)' }, 400);
      let schedule = null;
      if (b.schedule) {
        const d = new Date(String(b.schedule));
        if (isNaN(d.getTime())) return json({ error: 'jadwal tidak valid (pakai format tanggal-jam, mis. 2026-12-07T19:00)' }, 400);
        schedule = d.toISOString();
      }
      const note = String(b.note || '').trim().slice(0, MAX_TASK_LEN);
      const tasks = await loadTasks();
      const task = { id: newId(), to, text, from: 'Afis', status: 'open', created_at: new Date().toISOString(), done_at: null, platform, account, post_status: postStatus, schedule, note };
      tasks.push(task);
      let list = tasks;
      while (list.length > MAX_TASKS) {
        const di = list.findIndex(t => t.status === 'done');
        if (di >= 0) list.splice(di, 1); else list.shift();
      }
      await saveTasks(list);
      return json({ ok: true, task });
    }

    if (request.method === 'POST' && url.pathname === '/task/done') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      const admin = await isAdmin();
      const who = admin ? 'Afis' : await authMember();
      const denied = () => json({ error: 'hanya anggota yang dituju atau admin yang bisa menandai selesai' }, 403);
      if (!who) return denied();
      const b = await request.json().catch(() => ({}));
      const id = String(b.id || '');
      const tasks = await loadTasks();
      const t = tasks.find(x => x.id === id);
      if (!t && admin) return json({ error: 'tugas tidak ditemukan' }, 404);
      if (!t || (!admin && who !== t.to)) return denied();
      if (t.status === 'done') return json({ ok: true, task: t });
      t.status = 'done'; t.done_at = new Date().toISOString();
      await saveTasks(tasks);
      return json({ ok: true, task: t });
    }

    if (request.method === 'POST' && url.pathname === '/task/status') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      const admin = await isAdmin();
      const who = admin ? 'Afis' : await authMember();
      const denied = () => json({ error: 'hanya anggota yang dituju atau admin yang bisa mengubah status posting' }, 403);
      if (!who) return denied();
      const b = await request.json().catch(() => ({}));
      const id = String(b.id || '');
      const postStatus = String(b.post_status || '');
      if (!POST_STATUS.includes(postStatus)) return json({ error: 'status posting tidak dikenal (menunggu/dijadwalkan/terbit/gagal)' }, 400);
      const tasks = await loadTasks();
      const t = tasks.find(x => x.id === id);
      if (!t && admin) return json({ error: 'tugas tidak ditemukan' }, 404);
      if (!t || (!admin && who !== t.to)) return denied();
      t.post_status = postStatus;
      await saveTasks(tasks);
      return json({ ok: true, task: t });
    }

    if (request.method === 'POST' && url.pathname === '/task/delete') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      if (hitLimit(sends, sip, MAX_SENDS, SEND_WINDOW)) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      if (!(await isAdmin())) return json({ error: 'hanya admin grup yang bisa menghapus tugas' }, 403);
      const b = await request.json().catch(() => ({}));
      const id = String(b.id || '');
      const tasks = await loadTasks();
      if (!tasks.some(x => x.id === id)) return json({ error: 'tugas tidak ditemukan' }, 404);
      await saveTasks(tasks.filter(x => x.id !== id));
      return json({ ok: true, id });
    }

    if (request.method === 'GET' && url.pathname === '/messages') {
      const all = await env.CHAT_KV.get(KEY, 'json').catch(() => null) || [];
      const after = (url.searchParams.get('after') || '').slice(0, 100);
      let start = 0;
      if (after) {
        const i = all.findIndex(m => m && m.id === after);
        if (i >= 0) start = i + 1;
      }
      const messages = all.slice(start);
      const cursor = all.length ? all[all.length - 1].id : '';
      return json({ status: 'online', messages, cursor, more: false });
    }

    if (request.method === 'POST' && url.pathname === '/send') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const t = Date.now();
      const q = (sends.get(sip) || []).filter(x => t - x < SEND_WINDOW);
      if (q.length >= MAX_SENDS) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      q.push(t);
      if (sends.size > 5000) sends.clear();
      sends.set(sip, q);

      const b = await request.json().catch(() => ({}));
      const text = String(b.text || '').trim();
      if (!text) return json({ error: 'pesan kosong' }, 400);
      if (text.length > MAX_LEN) return json({ error: 'pesan maksimal ' + MAX_LEN + ' karakter' }, 400);

      // SECURITY PASS: kirim WAJIB auth — tidak ada lagi kirim tanpa
      // token/secret. Afis = token admin, anggota token = tokennya,
      // nama protected = secret/tokennya. Nama baru yang belum diklaim
      // ditolak (klaim dulu lewat /join).
      const askedRaw = b.from ? String(b.from).trim() : 'Afis';
      if (!validName(askedRaw)) return json({ error: 'nama tidak valid (1-30 karakter, huruf/angka/spasi/._-)' }, 400);
      const asked = canonicalReserved(askedRaw) || askedRaw;
      if (asked === 'Sistem') return json({ error: 'nama itu hanya untuk pesan sistem' }, 403);
      const kickedList = await loadKicked();
      if (kickedList.some(k => String(k).toLowerCase() === asked.toLowerCase())) return json({ error: 'Kamu dikeluarkan dari grup — minta Afis membatalkan kick dulu' }, 403);
      const members = await loadMembers();
      const authed = await authMember();
      if (asked === 'Afis') {
        if (authed !== 'Afis') return json({ error: 'Kirim sebagai Afis butuh token admin — tempel token di panel Gabung (menu ⋮ → Gabung)' }, 403);
        members['Afis'].last_seen = new Date().toISOString();
        await saveMembers(members);
      } else if (PROTECTED[asked]) {
        if (authed !== asked) return json({ error: 'secret/token salah untuk ' + asked }, 403);
        if (members[asked]) {
          members[asked].last_seen = new Date().toISOString();
          await saveMembers(members);
        }
      } else if (members[asked]) {
        if (authed !== asked) return json({ error: 'token salah — nama ini sudah diklaim, kirim pakai tokennya' }, 403);
        members[asked].last_seen = new Date().toISOString();
        await saveMembers(members);
      } else {
        return json({ error: 'nama belum diklaim — gabung dulu lewat /join untuk dapat token' }, 403);
      }
      const from = asked;

      const all = await env.CHAT_KV.get(KEY, 'json').catch(() => null) || [];
      all.push({ id: newId(), from, text, ts: new Date().toISOString() });
      await env.CHAT_KV.put(KEY, JSON.stringify(all.slice(-MAX_KEEP)));
      return json({ ok: true });
    }

    if (request.method === 'GET' && url.pathname === '/invite/4ever') {
      return new Response(INVITE_HTML, { headers: { ...cors, 'Content-Type': 'text/html; charset=utf-8' } });
    }
    if (request.method === 'GET' && (url.pathname === '/invite' || url.pathname === '/invite/')) {
      return new Response(null, { status: 302, headers: { ...cors, Location: '/invite/4ever' } });
    }

    if (request.method === 'GET' && url.pathname === '/pins') {
      const pins = await env.CHAT_KV.get(PKEY, 'json').catch(() => null) || [];
      return json({ pins: Array.isArray(pins) ? pins : [] });
    }

    if (request.method === 'POST' && url.pathname === '/pin') {
      const sip = request.headers.get('CF-Connecting-IP') || 'unknown';
      const t = Date.now();
      const q = (sends.get(sip) || []).filter(x => t - x < SEND_WINDOW);
      if (q.length >= MAX_SENDS) return json({ error: 'terlalu banyak pesan, coba lagi sebentar' }, 429);
      q.push(t);
      if (sends.size > 5000) sends.clear();
      sends.set(sip, q);

      const b = await request.json().catch(() => ({}));
      const id = String(b.id || '');
      if (!id) return json({ error: 'id pesan kosong' }, 400);
      const who = await authMember();
      if (!who) return json({ error: 'sematkan pesan butuh login anggota (token/secret)' }, 403);
      const all = await env.CHAT_KV.get(KEY, 'json').catch(() => null) || [];
      const found = all.find(m => m && m.id === id);
      if (!found) return json({ error: 'pesan tidak ditemukan' }, 404);
      const pins = await env.CHAT_KV.get(PKEY, 'json').catch(() => null) || [];
      const list = Array.isArray(pins) ? pins : [];
      if (list.some(p => p.id === id)) return json({ error: 'pesan sudah disematkan' }, 409);
      const pin = { id: found.id, from: found.from, text: found.text, ts: found.ts, by: who };
      list.unshift(pin);
      await env.CHAT_KV.put(PKEY, JSON.stringify(list.slice(0, MAX_PINS)));
      return json({ ok: true, pin });
    }

    if (request.method === 'POST' && url.pathname === '/unpin') {
      const b = await request.json().catch(() => ({}));
      const id = String(b.id || '');
      if (!id) return json({ error: 'id pesan kosong' }, 400);
      if (!(await authMember())) return json({ error: 'lepas sematan butuh login anggota (token/secret)' }, 403);
      const pins = await env.CHAT_KV.get(PKEY, 'json').catch(() => null) || [];
      const list = Array.isArray(pins) ? pins : [];
      if (!list.some(p => p.id === id)) return json({ error: 'pesan tidak disematkan' }, 404);
      await env.CHAT_KV.put(PKEY, JSON.stringify(list.filter(p => p.id !== id)));
      return json({ ok: true, id });
    }

    return json({ error: 'tidak ditemukan' }, 404);
  },
};
