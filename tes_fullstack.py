"""Pengujian full stack otomatis BATARA-AI: antarmuka (browser) -> API -> basis data.

Dua lapis tes, masing-masing punya kode:
  A01...  lapis API + basis data : memanggil API lewat HTTP, lalu memeriksa isi tabel dengan kueri SQL.
  U01...  lapis antarmuka        : mengendalikan browser sungguhan (Playwright) pada frontend yang berjalan,
                                   lalu memeriksa permintaan jaringan dan isi tabel.

Syarat: backend (uvicorn) dan frontend (npm run dev) sedang berjalan, file .env berisi DATABASE_URL.
Pemakaian (dari folder repo):
    python tes_fullstack.py              # semua tes
    python tes_fullstack.py --tanpa-ui   # hanya lapis API + basis data
Akun uji memakai email @example.com dan dihapus kembali di akhir (juga bila ada tes yang gagal).
"""
import asyncio, json, os, re, ssl, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import asyncpg
import httpx

API = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
WEB = os.environ.get("WEB_URL", "http://localhost:5173").rstrip("/")
SUF = str(int(time.time()))
PW = "Uji#2026pass"
SKIP_UI = "--tanpa-ui" in sys.argv
results = []


# ---------------------------------------------------------------- basis data
def _dsn():
    url = os.environ.get("DATABASE_URL")
    if not url:
        for p in (Path(".env"), Path("..") / ".env"):
            if p.exists():
                for line in p.read_text(encoding="utf8").splitlines():
                    if line.strip().startswith("DATABASE_URL"):
                        url = line.split("=", 1)[1].strip().strip('"').strip("'")
                        break
            if url:
                break
    if not url:
        sys.exit("DATABASE_URL tidak ditemukan (isi .env atau variabel lingkungan).")
    return url.split("?")[0].replace("postgresql+asyncpg://", "postgresql://", 1)


DSN = _dsn()
_host = urlparse(DSN).hostname or ""
SSL = None if _host in ("localhost", "127.0.0.1") else ssl.create_default_context()
_pool = ThreadPoolExecutor(max_workers=1)


def db(sql, *args):
    """Jalankan kueri SQL dan kembalikan baris (daftar tuple). Dijalankan di thread terpisah
    supaya tidak bentrok dengan event loop Playwright."""
    async def go():
        conn = await asyncpg.connect(DSN, ssl=SSL, statement_cache_size=0)
        try:
            rows = await conn.fetch(sql, *args)
            return [tuple(r.values()) for r in rows]
        finally:
            await conn.close()
    return _pool.submit(asyncio.run, go()).result()


def one(sql, *args):
    r = db(sql, *args)
    return r[0][0] if r else None


# ---------------------------------------------------------------- pencatat hasil
def test(code, fitur, uji, harapan, temuan=False):
    """Dekorator: menjalankan fungsi tes langsung dan mencatat hasilnya.
    Fungsi mengembalikan (ok, observasi)."""
    def deco(fn):
        try:
            ok, obs = fn()
        except Exception as e:  # galat tak terduga dihitung gagal, tes lain tetap jalan
            ok, obs = False, f"galat {type(e).__name__}: {str(e)[:200]}"
        status = "Temuan" if temuan else ("Lolos" if ok else "Gagal")
        results.append({"kode": code, "fitur": fitur, "uji": uji, "harapan": harapan, "observasi": obs, "status": status})
        print(f"{code} {status.upper():6} | {uji} | {obs}", flush=True)
        return fn
    return deco


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


c = httpx.Client(base_url=API, timeout=60)


def reg(name, email, pw=PW):
    return c.post("/auth/register", json={"name": name, "email": email, "password": pw})


def login(email, pw=PW):
    return c.post("/auth/login", data={"username": email, "password": pw})


def token(email):
    return login(email).json()["access_token"]


def promote(email):
    db("update users set role='instructor' where email=$1", email)


def uid(email):
    return str(one("select id from users where email=$1", email))


CLEAN = []  # email akun uji untuk dibersihkan


def new_user(name, email, instructor=False):
    CLEAN.append(email)
    r = reg(name, email)
    if instructor:
        promote(email)
    return r


# contoh isi proyek: program kedip LED (lima blok) dalam format Blockly yang sama dengan basis data
def _n(v):
    return {"block": {"type": "math_number", "fields": {"NUM": v}}}


BLINK = {"blocks": {"languageVersion": 0, "blocks": [{
    "type": "arduino_pin_mode", "x": 30, "y": 30, "fields": {"PIN": "13", "MODE": "OUTPUT"},
    "next": {"block": {"type": "arduino_delay", "inputs": {"MS": _n(1000)},
    "next": {"block": {"type": "arduino_digital_write", "fields": {"PIN": "13", "STATE": "HIGH"},
    "next": {"block": {"type": "arduino_delay", "inputs": {"MS": _n(1000)},
    "next": {"block": {"type": "arduino_digital_write", "fields": {"PIN": "13", "STATE": "LOW"}}}}}}}}}}]}}
BLINK_LINES = ["pinMode(13, 'OUTPUT')", "delay(1000)", "digitalWrite(13, 'HIGH')", "delay(1000)", "digitalWrite(13, 'LOW')"]


def in_order(text, lines):
    pos = 0
    for ln in lines:
        i = text.find(ln, pos)
        if i < 0:
            return False
        pos = i + len(ln)
    return True


def preflight():
    try:
        r = c.get("/health")
        assert r.status_code == 200
    except Exception as e:
        sys.exit(f"Backend tidak menjawab di {API} ({e}). Jalankan: uvicorn app.main:app --port 8000")
    if not SKIP_UI:
        try:
            assert httpx.get(WEB, timeout=20).status_code == 200
        except Exception as e:
            sys.exit(f"Frontend tidak menjawab di {WEB} ({e}). Jalankan di folder frontend: npm run dev")
    try:
        db("select 1")
    except Exception as e:
        sys.exit(f"Basis data tidak dapat dihubungi ({e}).")


# ================================================================ LAPIS API + BASIS DATA
def lapis_api():
    eA, eB, eI = f"uji.siswa.a.{SUF}@example.com", f"uji.siswa.b.{SUF}@example.com", f"uji.guru.{SUF}@example.com"
    S = {}

    @test("A01", "Akun", "Registrasi siswa baru", "201, peran student, kata sandi tidak muncul di respons")
    def _():
        r = new_user("Siswa A", eA); j = r.json()
        new_user("Siswa B", eB); new_user("Guru Uji", eI, instructor=True)
        return (r.status_code == 201 and j.get("role") == "student" and "password" not in json.dumps(j).lower(),
                f"{r.status_code}, role={j.get('role')}")

    @test("A02", "Akun", "Registrasi dengan email yang sudah terdaftar", "400")
    def _():
        r = reg("Siswa A2", eA)
        return r.status_code == 400, str(r.status_code)

    @test("A03", "Akun", "Login dengan kata sandi benar", "200 dan memberi token JWT")
    def _():
        r = login(eA); S["tA"] = r.json().get("access_token")
        S["tB"] = token(eB); S["tI"] = token(eI)
        return r.status_code == 200 and bool(S["tA"]) and S["tA"].count(".") == 2, f"{r.status_code}, token={'ada' if S['tA'] else 'tidak'}"

    @test("A04", "Akun", "Login dengan kata sandi salah", "401 tanpa token")
    def _():
        r = login(eA, "salah-sekali")
        return r.status_code == 401 and "access_token" not in r.json(), str(r.status_code)

    @test("A05", "Akun", "GET /auth/me dengan token", "200 dan data pengguna yang login")
    def _():
        r = c.get("/auth/me", headers=H(S["tA"]))
        return r.status_code == 200 and r.json()["email"] == eA, f"{r.status_code} {r.json().get('email')}"

    @test("A06", "Akun", "GET /auth/me tanpa token", "401")
    def _():
        r = c.get("/auth/me")
        return r.status_code == 401, str(r.status_code)

    @test("A07", "Akun", "Kata sandi di basis data", "tersimpan sebagai hash bcrypt, bukan teks asli")
    def _():
        h = one("select password_hash from users where email=$1", eA)
        return h.startswith("$2") and h != PW and len(h) == 60, f"awalan {h[:4]}, panjang {len(h)}"

    @test("A08", "Akun", "Akun baru berperan student di basis data", "kolom role bernilai student")
    def _():
        r = one("select role::text from users where email=$1", eA)
        return r == "student", str(r)

    @test("A09", "Proyek", "Siswa membuat proyek", "201 dan satu baris di tabel projects milik siswa tersebut")
    def _():
        r = c.post("/projects/", headers=H(S["tA"]), json={"title": "Kedip LED", "description": "uji"})
        S["pid"] = r.json().get("id")
        owner = one("select owner_id::text from projects where id=$1::uuid", S["pid"])
        return r.status_code == 201 and owner == uid(eA), f"{r.status_code}, pemilik sesuai={owner == uid(eA)}"

    @test("A10", "Proyek", "Simpan susunan blok, rangkaian simulator, dan kode, lalu muat ulang",
          "data yang dimuat dan data di tabel sama dengan yang dikirim, termasuk kunci __circuit")
    def _():
        circuit = {"parts": [{"id": "uno", "type": "arduino", "x": 250, "y": 330, "props": {}}], "wires": []}
        wj = {**BLINK, "__circuit": circuit}
        code = "pinMode(13, 'OUTPUT')\n"
        r = c.put(f"/projects/{S['pid']}", headers=H(S["tA"]), json={"workspace_json": wj, "generated_code": code})
        g = c.get(f"/projects/{S['pid']}", headers=H(S["tA"])).json()
        d = db("select workspace_json::text, generated_code from projects where id=$1::uuid", S["pid"])[0]
        dj = json.loads(d[0])
        ok = r.status_code == 200 and g["workspace_json"] == wj and g["generated_code"] == code and dj == wj and d[1] == code
        return ok, f"PUT {r.status_code}; GET sama={g['workspace_json'] == wj}; tabel sama={dj == wj}"

    @test("A11", "Proyek", "Siswa lain membuka proyek milik siswa A", "403")
    def _():
        r = c.get(f"/projects/{S['pid']}", headers=H(S["tB"]))
        return r.status_code == 403, str(r.status_code)

    @test("A12", "Proyek", "Siswa lain mengubah proyek milik siswa A", "403 dan judul di tabel tidak berubah")
    def _():
        r = c.put(f"/projects/{S['pid']}", headers=H(S["tB"]), json={"title": "dibajak"})
        t = one("select title from projects where id=$1::uuid", S["pid"])
        return r.status_code == 403 and t == "Kedip LED", f"{r.status_code}, judul='{t}'"

    @test("A13", "Proyek", "Siswa lain menghapus proyek milik siswa A", "403 dan baris di tabel masih ada")
    def _():
        r = c.delete(f"/projects/{S['pid']}", headers=H(S["tB"]))
        n = one("select count(*) from projects where id=$1::uuid", S["pid"])
        return r.status_code == 403 and n == 1, f"{r.status_code}, baris={n}"

    @test("A14", "Proyek", "Daftar proyek milik siswa B", "200 dan kosong (tidak memuat proyek siswa A)")
    def _():
        r = c.get("/projects/me", headers=H(S["tB"]))
        return r.status_code == 200 and r.json() == [], f"{r.status_code}, jumlah={len(r.json())}"

    @test("A15", "Kelas", "Siswa membuat kelas", "403")
    def _():
        r = c.post("/classes/", headers=H(S["tA"]), json={"name": "Kelas Bajakan"})
        return r.status_code == 403, str(r.status_code)

    @test("A16", "Kelas", "Instruktur membuat kelas", "201 dan satu baris di tabel classes milik instruktur")
    def _():
        r = c.post("/classes/", headers=H(S["tI"]), json={"name": "Robotika 7A"}); S["cid"] = r.json().get("id")
        own = one("select instructor_id::text from classes where id=$1::uuid", S["cid"])
        return r.status_code == 201 and own == uid(eI), f"{r.status_code}, pemilik sesuai={own == uid(eI)}"

    @test("A17", "Kelas", "Instruktur mendaftarkan siswa lewat email", "201 dan satu baris di tabel class_enrollments")
    def _():
        r = c.post(f"/classes/{S['cid']}/enroll", headers=H(S["tI"]), json={"student_email": eA})
        n = one("select count(*) from class_enrollments where class_id=$1::uuid", S["cid"])
        return r.status_code == 201 and n == 1, f"{r.status_code}, baris={n}"

    @test("A18", "Kelas", "Mendaftarkan siswa yang sama dua kali", "400 (ditolak batasan UNIQUE) dan baris tetap satu")
    def _():
        r = c.post(f"/classes/{S['cid']}/enroll", headers=H(S["tI"]), json={"student_email": eA})
        n = one("select count(*) from class_enrollments where class_id=$1::uuid", S["cid"])
        return r.status_code == 400 and n == 1, f"{r.status_code}, baris={n}"

    @test("A19", "Kelas", "Mendaftarkan email yang tidak terdaftar", "404")
    def _():
        r = c.post(f"/classes/{S['cid']}/enroll", headers=H(S["tI"]), json={"student_email": f"tidakada.{SUF}@example.com"})
        return r.status_code == 404, str(r.status_code)

    @test("A20", "Kelas", "Siswa mencoba mendaftarkan siswa lain", "403")
    def _():
        r = c.post(f"/classes/{S['cid']}/enroll", headers=H(S["tA"]), json={"student_email": eB})
        return r.status_code == 403, str(r.status_code)

    @test("A21", "Kelas", "Siswa A melihat kelas yang diikuti", "200 dan memuat kelas tersebut")
    def _():
        r = c.get("/classes/enrolled-in", headers=H(S["tA"]))
        return r.status_code == 200 and any(x["id"] == S["cid"] for x in r.json()), f"{r.status_code}, kelas={[x['name'] for x in r.json()]}"

    @test("A22", "Pengumpulan", "Siswa terdaftar mengumpulkan proyek ke kelas", "200 dan class_id di tabel projects terisi")
    def _():
        r = c.put(f"/projects/{S['pid']}", headers=H(S["tA"]), json={"class_id": S["cid"]})
        cid = one("select class_id::text from projects where id=$1::uuid", S["pid"])
        return r.status_code == 200 and cid == S["cid"], f"{r.status_code}, class_id sama={cid == S['cid']}"

    @test("A23", "Pengumpulan", "Siswa yang tidak terdaftar mengumpulkan proyek ke kelas", "403 dan class_id tetap kosong")
    def _():
        S["pB"] = c.post("/projects/", headers=H(S["tB"]), json={"title": "Proyek B"}).json()["id"]
        r = c.put(f"/projects/{S['pB']}", headers=H(S["tB"]), json={"class_id": S["cid"]})
        cid = one("select class_id from projects where id=$1::uuid", S["pB"])
        return r.status_code == 403 and cid is None, f"{r.status_code}, class_id={cid}"

    @test("A24", "Kelas", "Instruktur melihat daftar proyek dan daftar siswa kelasnya", "200, memuat proyek siswa A dan siswa A")
    def _():
        r1 = c.get(f"/classes/{S['cid']}/projects", headers=H(S["tI"])); r2 = c.get(f"/classes/{S['cid']}/students", headers=H(S["tI"]))
        ok = r1.status_code == 200 and r2.status_code == 200 and any(x["id"] == S["pid"] for x in r1.json()) and len(r2.json()) == 1
        return ok, f"{r1.status_code} proyek={len(r1.json())}; {r2.status_code} siswa={len(r2.json())}"

    @test("A25", "Kelas", "Siswa melihat daftar siswa kelas", "403")
    def _():
        r = c.get(f"/classes/{S['cid']}/students", headers=H(S["tA"]))
        return r.status_code == 403, str(r.status_code)

    @test("A26", "Pengumpulan", "Instruktur membuka proyek siswa yang dikumpulkan ke kelasnya", "200")
    def _():
        r = c.get(f"/projects/{S['pid']}", headers=H(S["tI"]))
        return r.status_code == 200, str(r.status_code)

    @test("A27", "Penilaian", "Siswa memberi penilaian pada proyeknya sendiri", "403 dan tidak ada baris di instructor_reviews")
    def _():
        r = c.post(f"/projects/{S['pid']}/reviews", headers=H(S["tA"]), json={"status": "approved", "comment": "nilai sendiri"})
        n = one("select count(*) from instructor_reviews where project_id=$1::uuid", S["pid"])
        return r.status_code == 403 and n == 0, f"{r.status_code}, baris={n}"

    @test("A28", "Penilaian", "Instruktur memberi penilaian dua kali pada proyek yang dikumpulkan",
          "201 dan 201; dua baris di instructor_reviews")
    def _():
        r1 = c.post(f"/projects/{S['pid']}/reviews", headers=H(S["tI"]), json={"status": "needs_revision", "comment": "Tambahkan resistor"})
        time.sleep(0.05)
        r2 = c.post(f"/projects/{S['pid']}/reviews", headers=H(S["tI"]), json={"status": "approved", "comment": "Sudah bagus"})
        n = one("select count(*) from instructor_reviews where project_id=$1::uuid", S["pid"])
        return r1.status_code == 201 and r2.status_code == 201 and n == 2, f"{r1.status_code}, {r2.status_code}, baris={n}"

    @test("A29", "Penilaian", "Siswa pemilik membaca riwayat penilaian", "200, dua entri, yang terbaru (approved) di urutan pertama")
    def _():
        r = c.get(f"/projects/{S['pid']}/reviews", headers=H(S["tA"]))
        st = [x["status"] for x in r.json()]
        return r.status_code == 200 and st == ["approved", "needs_revision"], f"{r.status_code}, {st}"

    @test("A30", "Penilaian", "Siswa lain membaca riwayat penilaian proyek siswa A", "ditolak (403)")
    def _():
        r = c.get(f"/projects/{S['pid']}/reviews", headers=H(S["tB"]))
        return r.status_code == 403, str(r.status_code)

    @test("A31", "Penilaian", "Instruktur menilai proyek yang tidak dikumpulkan ke kelasnya", "403 dan tidak ada baris baru")
    def _():
        r = c.post(f"/projects/{S['pB']}/reviews", headers=H(S["tI"]), json={"status": "reviewed"})
        n = one("select count(*) from instructor_reviews where project_id=$1::uuid", S["pB"])
        return r.status_code == 403 and n == 0, f"{r.status_code}, baris={n}"

    @test("A32", "Galeri", "Proyek yang belum diterbitkan", "tidak muncul di galeri")
    def _():
        g = [x["id"] for x in c.get("/projects/gallery", headers=H(S["tB"])).json()]
        return S["pid"] not in g, f"ada di galeri={S['pid'] in g}"

    @test("A33", "Galeri", "Menyukai proyek yang belum diterbitkan", "ditolak (404) dan tidak ada baris di gallery_likes")
    def _():
        r = c.post(f"/projects/{S['pid']}/like", headers=H(S["tB"]))
        n = one("select count(*) from gallery_likes where project_id=$1::uuid", S["pid"])
        return r.status_code == 404 and n == 0, f"{r.status_code}, baris={n}"

    @test("A34", "Galeri", "Menerbitkan proyek lalu membuka galeri", "200, proyek muncul dengan nama pembuat Siswa A")
    def _():
        r = c.put(f"/projects/{S['pid']}", headers=H(S["tA"]), json={"is_published": True})
        item = next((x for x in c.get("/projects/gallery", headers=H(S["tB"])).json() if x["id"] == S["pid"]), None)
        return r.status_code == 200 and item is not None and item["owner_name"] == "Siswa A", f"{r.status_code}, nama={item and item['owner_name']}"

    @test("A35", "Galeri", "Menyukai proyek terbitan dua kali oleh pengguna yang sama", "204 keduanya; jumlah suka tetap 1; satu baris di tabel")
    def _():
        a = c.post(f"/projects/{S['pid']}/like", headers=H(S["tB"])); b = c.post(f"/projects/{S['pid']}/like", headers=H(S["tB"]))
        item = next(x for x in c.get("/projects/gallery", headers=H(S["tB"])).json() if x["id"] == S["pid"])
        n = one("select count(*) from gallery_likes where project_id=$1::uuid", S["pid"])
        return a.status_code == 204 and b.status_code == 204 and item["like_count"] == 1 and item["liked_by_me"] and n == 1, \
            f"{a.status_code}, {b.status_code}, jumlah={item['like_count']}, baris={n}"

    @test("A36", "Galeri", "Membatalkan suka", "204 dan jumlah suka 0")
    def _():
        r = c.delete(f"/projects/{S['pid']}/like", headers=H(S["tB"]))
        item = next(x for x in c.get("/projects/gallery", headers=H(S["tB"])).json() if x["id"] == S["pid"])
        c.post(f"/projects/{S['pid']}/like", headers=H(S["tB"]))  # dikembalikan untuk uji hapus berantai
        return r.status_code == 204 and item["like_count"] == 0, f"{r.status_code}, jumlah={item['like_count']}"

    @test("A37", "Forum", "Membuka daftar topik tanpa token", "401")
    def _():
        r = c.get("/forum/threads")
        return r.status_code == 401, str(r.status_code)

    @test("A38", "Forum", "Membuat topik yang dikaitkan ke proyek", "201 dan satu baris di forum_threads dengan project_id sesuai")
    def _():
        r = c.post("/forum/threads", headers=H(S["tA"]), json={"title": "Kenapa LED tidak menyala?", "project_id": S["pid"]})
        S["tid"] = r.json().get("id")
        pid = one("select project_id::text from forum_threads where id=$1::uuid", S["tid"])
        return r.status_code == 201 and pid == S["pid"], f"{r.status_code}, project_id sesuai={pid == S['pid']}"

    @test("A39", "Forum", "Membuat topik yang dikaitkan ke proyek yang tidak ada", "404")
    def _():
        r = c.post("/forum/threads", headers=H(S["tA"]), json={"title": "x", "project_id": "00000000-0000-0000-0000-000000000000"})
        return r.status_code == 404, str(r.status_code)

    @test("A40", "Forum", "Siswa B membalas topik siswa A", "201; satu baris di forum_posts; daftar topik menampilkan 1 balasan dan penulis benar")
    def _():
        r = c.post(f"/forum/threads/{S['tid']}/posts", headers=H(S["tB"]), json={"content": "Tambahkan resistor 220 ohm"})
        th = next(x for x in c.get("/forum/threads", headers=H(S["tB"])).json() if x["id"] == S["tid"])
        n = one("select count(*) from forum_posts where thread_id=$1::uuid", S["tid"])
        return r.status_code == 201 and n == 1 and th["post_count"] == 1 and th["author_name"] == "Siswa A", \
            f"{r.status_code}, baris={n}, post_count={th['post_count']}, penulis={th['author_name']}"

    @test("A41", "Penghapusan", "Pemilik menghapus proyek yang punya penilaian dan suka", "204; penilaian dan suka ikut terhapus (0 dan 0)")
    def _():
        r = c.delete(f"/projects/{S['pid']}", headers=H(S["tA"]))
        a = one("select count(*) from instructor_reviews where project_id=$1::uuid", S["pid"])
        b = one("select count(*) from gallery_likes where project_id=$1::uuid", S["pid"])
        return r.status_code == 204 and a == 0 and b == 0, f"{r.status_code}, penilaian={a}, suka={b}"

    @test("A42", "Penghapusan", "Topik forum yang dikaitkan ke proyek yang dihapus", "topik tetap ada dan project_id menjadi NULL")
    def _():
        row = db("select count(*), max(project_id::text) from forum_threads where id=$1::uuid", S["tid"])[0]
        return row[0] == 1 and row[1] is None, f"topik={row[0]}, project_id={row[1]}"

    @test("A43", "Penghapusan", "Instruktur menghapus kelas yang masih berisi siswa dan proyek",
          "204; pendaftaran ikut terhapus; proyek tetap ada dengan class_id NULL")
    def _():
        pc = c.post("/projects/", headers=H(S["tA"]), json={"title": "Proyek dalam kelas"}).json()["id"]
        c.put(f"/projects/{pc}", headers=H(S["tA"]), json={"class_id": S["cid"]})
        r = c.delete(f"/classes/{S['cid']}", headers=H(S["tI"]))
        en = one("select count(*) from class_enrollments where class_id=$1::uuid", S["cid"])
        row = db("select count(*), max(class_id::text) from projects where id=$1::uuid", pc)[0]
        return r.status_code == 204 and en == 0 and row[0] == 1 and row[1] is None, f"{r.status_code}, pendaftaran={en}, proyek={row[0]}, class_id={row[1]}"

    @test("A44", "Penilaian", "TEMUAN: pemilik mengubah proyek setelah instruktur menyatakan approved",
          "belum ada aturan penguncian pada kode; perilaku saat ini dicatat", temuan=True)
    def _():
        pn = c.post("/projects/", headers=H(S["tA"]), json={"title": "Uji penguncian"}).json()["id"]
        cid2 = c.post("/classes/", headers=H(S["tI"]), json={"name": "Kelas Temuan"}).json()["id"]
        c.post(f"/classes/{cid2}/enroll", headers=H(S["tI"]), json={"student_email": eA})
        c.put(f"/projects/{pn}", headers=H(S["tA"]), json={"class_id": cid2})
        c.post(f"/projects/{pn}/reviews", headers=H(S["tI"]), json={"status": "approved"})
        r = c.put(f"/projects/{pn}", headers=H(S["tA"]), json={"title": "Diubah setelah approved"})
        c.delete(f"/classes/{cid2}", headers=H(S["tI"]))
        return True, f"{r.status_code}; proyek yang sudah approved masih dapat diubah"


# ================================================================ LAPIS ANTARMUKA (BROWSER)
def lapis_ui():
    from playwright.sync_api import sync_playwright, expect

    uA, uB, uI = f"uji.ui.siswa.{SUF}@example.com", f"uji.ui.teman.{SUF}@example.com", f"uji.ui.guru.{SUF}@example.com"
    S = {}
    CLEAN.extend([uA])
    new_user("Siswa UI Teman", uB); new_user("Guru UI", uI, instructor=True)
    tB = token(uB); tI = token(uI)

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:
            browser = p.chromium.launch(channel="chrome")
        answer = {"v": None}

        def new_page():
            ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
            pg = ctx.new_page()
            pg.set_default_timeout(15000)
            pg.on("dialog", lambda d: d.accept(answer["v"]) if d.type == "prompt" else d.accept())
            return ctx, pg

        def do_login(pg, email, pw=PW):
            pg.goto(WEB)
            pg.get_by_placeholder("you@example.com").fill(email)
            pg.locator("input[type=password]").first.fill(pw)
            pg.get_by_role("button", name="Log in", exact=True).click()

        def card(pg, title):
            return pg.locator(".card-with-thumb", has=pg.locator("h3", has_text=title))

        ctxA, pgA = new_page()

        @test("U01", "Akun", "Registrasi lewat formulir (nama, email, kata sandi, konfirmasi)",
              "pesan 'Registered!' tampil dan satu baris di tabel users dengan peran student")
        def _():
            pgA.goto(WEB)
            pgA.get_by_role("button", name="Need an account? Register").click()
            pgA.get_by_placeholder("Your name").fill("Siswa UI")
            pgA.get_by_placeholder("you@example.com").fill(uA)
            pw = pgA.locator("input[type=password]")
            pw.nth(0).fill(PW); pw.nth(1).fill(PW)
            pgA.get_by_role("button", name="Register", exact=True).click()
            expect(pgA.get_by_text("Registered! Now log in below.")).to_be_visible()
            role = one("select role::text from users where email=$1", uA)
            return role == "student", f"pesan tampil, role di tabel={role}"

        @test("U02", "Akun", "Registrasi dengan konfirmasi kata sandi yang berbeda",
              "pesan 'Passwords do not match.' tampil dan tidak ada baris baru di tabel users")
        def _():
            ctx, pg = new_page()
            e = f"uji.ui.beda.{SUF}@example.com"
            CLEAN.append(e)
            pg.goto(WEB)
            pg.get_by_role("button", name="Need an account? Register").click()
            pg.get_by_placeholder("Your name").fill("Beda")
            pg.get_by_placeholder("you@example.com").fill(e)
            pw = pg.locator("input[type=password]")
            pw.nth(0).fill(PW); pw.nth(1).fill(PW + "x")
            pg.get_by_role("button", name="Register", exact=True).click()
            expect(pg.get_by_text("Passwords do not match.")).to_be_visible()
            n = one("select count(*) from users where email=$1", e)
            ctx.close()
            return n == 0, f"pesan tampil, baris={n}"

        @test("U03", "Akun", "Login lewat formulir dengan akun yang benar",
              "POST /auth/login 200, halaman 'Your Projects' tampil, token ada di sessionStorage dan tidak di localStorage")
        def _():
            with pgA.expect_response(lambda r: r.url.endswith("/auth/login")) as ri:
                do_login(pgA, uA)
            expect(pgA.get_by_role("heading", name="Your Projects")).to_be_visible()
            ss = pgA.evaluate("sessionStorage.getItem('token')"); ls = pgA.evaluate("localStorage.getItem('token')")
            return ri.value.status == 200 and bool(ss) and ls is None, f"{ri.value.status}, sessionStorage={'ada' if ss else 'kosong'}, localStorage={'ada' if ls else 'kosong'}"

        @test("U04", "Akun", "Login lewat formulir dengan kata sandi salah",
              "POST /auth/login 401, pesan galat tampil, tetap di halaman login, tidak ada token")
        def _():
            ctx, pg = new_page()
            with pg.expect_response(lambda r: r.url.endswith("/auth/login")) as ri:
                do_login(pg, uA, "salah-sekali")
            expect(pg.locator(".text-error")).to_be_visible()
            ss = pg.evaluate("sessionStorage.getItem('token')")
            ctx.close()
            return ri.value.status == 401 and ss is None, f"{ri.value.status}, token={'ada' if ss else 'kosong'}"

        @test("U05", "Proyek", "Membuat proyek baru dari antarmuka (tombol '+ New project')",
              "POST /projects/ 201, kartu proyek muncul di daftar, satu baris di tabel projects milik siswa")
        def _():
            answer["v"] = "Proyek dari UI"
            with pgA.expect_response(lambda r: r.request.method == "POST" and r.url.rstrip("/").endswith("/projects")) as ri:
                pgA.get_by_role("button", name="+ New project").click()
            expect(pgA.get_by_role("button", name="Back to projects")).to_be_visible()
            n = one("select count(*) from projects p join users u on u.id=p.owner_id where u.email=$1 and p.title='Proyek dari UI'", uA)
            pgA.get_by_role("button", name="Back to projects").click()
            expect(card(pgA, "Proyek dari UI")).to_be_visible()
            return ri.value.status == 201 and n == 1, f"{ri.value.status}, baris={n}"

        # proyek berisi program kedip LED disiapkan lewat API pada akun siswa UI
        tA = token(uA)
        S["pid"] = c.post("/projects/", headers=H(tA), json={"title": "Kedip LED UI", "workspace_json": BLINK}).json()["id"]
        pgA.reload()

        @test("U06", "Editor blok", "Membuka proyek berisi lima blok kedip LED",
              "blok dari basis data tampil di kanvas dan panel kode memuat lima baris Python berurutan")
        def _():
            card(pgA, "Kedip LED UI").click()
            expect(pgA.locator("pre").first).to_contain_text("digitalWrite(13, 'LOW')")
            code = pgA.locator("pre").first.inner_text()
            S["code"] = code
            blocks = pgA.locator(".blocklyDraggable").count()
            return in_order(code, BLINK_LINES) and blocks >= 5, f"urutan benar={in_order(code, BLINK_LINES)}, elemen blok={blocks}"

        @test("U07", "Simulator", "Memilih contoh rangkaian 'LED berkedip' lalu menekan Run",
              "LED menyala lalu padam sesuai program; tidak ada permintaan jaringan ke server saat program berjalan")
        def _():
            pgA.get_by_test_id("preset-select").select_option("blink")
            led = pgA.get_by_test_id("circuit-canvas").locator("[data-led-on]")
            expect(led).to_have_count(1)
            reqs = []
            pgA.on("request", lambda r: reqs.append(r.url) if r.url.startswith(API) else None)
            pgA.get_by_role("button", name="Run", exact=True).click()
            expect(led).to_have_attribute("data-led-on", "1", timeout=6000)
            expect(led).to_have_attribute("data-led-on", "0", timeout=6000)
            return len(reqs) == 0, f"LED menyala lalu padam; permintaan ke server saat Run={len(reqs)}"

        @test("U08", "Proyek", "Menekan Save setelah memilih rangkaian",
              "PUT /projects/{id} 200; kode dan rangkaian (LED, resistor) tersimpan di tabel projects")
        def _():
            with pgA.expect_response(lambda r: r.request.method == "PUT" and S["pid"] in r.url) as ri:
                pgA.get_by_role("button", name="Save", exact=True).click()
            expect(pgA.get_by_text("Saved at")).to_be_visible()
            d = db("select generated_code, workspace_json::text from projects where id=$1::uuid", S["pid"])[0]
            wj = json.loads(d[1]); types = sorted(x["type"] for x in wj.get("__circuit", {}).get("parts", []))
            ok = ri.value.status == 200 and in_order(d[0], BLINK_LINES) and types == ["arduino", "led", "resistor"]
            return ok, f"{ri.value.status}, kode tersimpan benar={in_order(d[0], BLINK_LINES)}, komponen={types}"

        @test("U09", "Proyek", "Memuat ulang halaman lalu membuka proyek yang sama",
              "tetap masuk (sesi sama), kode sama dengan sebelumnya, LED dan resistor muncul kembali di simulator")
        def _():
            pgA.reload()
            expect(pgA.get_by_role("heading", name="Your Projects")).to_be_visible()
            card(pgA, "Kedip LED UI").click()
            expect(pgA.locator("pre").first).to_contain_text("digitalWrite(13, 'LOW')")
            code = pgA.locator("pre").first.inner_text()
            led = pgA.get_by_test_id("circuit-canvas").locator("[data-led-on]").count()
            return code == S["code"] and led == 1, f"kode sama={code == S['code']}, LED={led}"

        @test("U10", "Akun", "Membuka sistem di tab baru tanpa sesi (mensimulasikan tab ditutup lalu dibuka lagi)",
              "halaman login tampil, tidak otomatis masuk")
        def _():
            ctx, pg = new_page()
            pg.goto(WEB)
            expect(pg.get_by_role("button", name="Log in", exact=True)).to_be_visible()
            ctx.close()
            return True, "halaman login tampil"

        ctxI, pgI = new_page()
        do_login(pgI, uI)

        @test("U11", "Kelas", "Instruktur membuat kelas lalu mendaftarkan siswa lewat email di dasbor",
              "kelas muncul di daftar; pesan 'Enrolled successfully.'; baris di tabel classes dan class_enrollments")
        def _():
            pgI.get_by_role("button", name="Instructor Dashboard").click()
            pgI.get_by_placeholder("New class name").fill("Kelas UI 7A")
            pgI.get_by_role("button", name="Create class").click()
            pgI.get_by_text("Kelas UI 7A", exact=True).click()
            pgI.get_by_placeholder("Student's email").fill(uA)
            pgI.get_by_role("button", name="Enroll").click()
            expect(pgI.get_by_text("Enrolled successfully.")).to_be_visible()
            a = one("select count(*) from classes cl join users u on u.id=cl.instructor_id where u.email=$1 and cl.name='Kelas UI 7A'", uI)
            b = one("select count(*) from class_enrollments e join users u on u.id=e.student_id where u.email=$1", uA)
            return a == 1 and b == 1, f"kelas={a}, pendaftaran={b}"

        @test("U12", "Pengumpulan", "Siswa memilih kelas pada 'Submit to class'",
              "PUT /projects/{id} 200 dan class_id di tabel projects terisi; lencana 'In a class' tampil di daftar")
        def _():
            pgA.reload()
            card(pgA, "Kedip LED UI").click()
            with pgA.expect_response(lambda r: r.request.method == "PUT" and S["pid"] in r.url) as ri:
                pgA.locator("div.field", has=pgA.locator("label", has_text="Submit to class")).locator("select").select_option(label="Kelas UI 7A")
            cid = one("select class_id::text from projects where id=$1::uuid", S["pid"])
            pgA.get_by_role("button", name="Back to projects").click()
            expect(card(pgA, "Kedip LED UI").get_by_text("In a class")).to_be_visible()
            return ri.value.status == 200 and cid is not None, f"{ri.value.status}, class_id terisi={cid is not None}"

        @test("U13", "Penilaian", "Instruktur membuka proyek siswa dari kelas, melihat kode, lalu mengirim review needs_revision",
              "kode siswa tampil; pesan 'Review submitted.'; satu baris di instructor_reviews dengan status dan komentar sesuai")
        def _():
            pgI.get_by_role("button", name="Back to classes").click()
            pgI.get_by_text("Kelas UI 7A", exact=True).click()
            pgI.get_by_text("Kedip LED UI", exact=True).click()
            expect(pgI.locator("pre").first).to_contain_text("pinMode(13, 'OUTPUT')")
            pgI.locator("form select").select_option("needs_revision")
            pgI.get_by_placeholder("Leave feedback for the student...").fill("Tambahkan resistor 220 ohm")
            pgI.get_by_role("button", name="Submit review").click()
            expect(pgI.get_by_text("Review submitted.")).to_be_visible()
            row = db("select status::text, comment from instructor_reviews where project_id=$1::uuid", S["pid"])
            return row == [("needs_revision", "Tambahkan resistor 220 ohm")], f"{row}"

        @test("U14", "Penilaian", "Siswa membuka proyeknya setelah dinilai",
              "bagian 'Instructor feedback' menampilkan status needs_revision dan komentar instruktur")
        def _():
            card(pgA, "Kedip LED UI").click()
            pgA.get_by_role("button", name="Refresh").click()
            expect(pgA.get_by_text("Tambahkan resistor 220 ohm")).to_be_visible()
            expect(pgA.locator(".post .badge", has_text="needs_revision")).to_be_visible()
            return True, "status dan komentar tampil"

        @test("U15", "Galeri", "Siswa menerbitkan proyek ke galeri; siswa lain menyukainya",
              "PUT 200 dan is_published true; di galeri tombol suka berubah menjadi '♥ 1'; satu baris di gallery_likes")
        def _():
            with pgA.expect_response(lambda r: r.request.method == "PUT" and S["pid"] in r.url) as ri:
                pgA.get_by_label("Publish to Gallery").click()
            expect(pgA.get_by_label("Publish to Gallery")).to_be_checked()
            pub = one("select is_published from projects where id=$1::uuid", S["pid"])
            ctxB, pgB = new_page()
            do_login(pgB, uB)
            pgB.get_by_role("button", name="Gallery").click()
            tile = pgB.locator(".card-with-thumb", has=pgB.locator("h3", has_text="Kedip LED UI"))
            expect(tile).to_be_visible()
            tile.locator("button.badge-btn").click()
            expect(tile.locator("button.badge-btn")).to_have_text(re.compile("♥ 1"))
            n = one("select count(*) from gallery_likes where project_id=$1::uuid", S["pid"])
            ctxB.close()
            return ri.value.status == 200 and pub is True and n == 1, f"{ri.value.status}, terbit={pub}, suka={n}"

        @test("U16", "Forum", "Siswa membuat topik forum, siswa lain membalasnya",
              "topik tampil di daftar; balasan tampil di topik; baris di forum_threads dan forum_posts dengan penulis benar")
        def _():
            pgA.get_by_role("button", name="Back to projects").click()
            pgA.get_by_role("button", name="Forum").click()
            answer["v"] = "Kenapa LED saya redup?"
            pgA.get_by_role("button", name="+ New thread").click()
            expect(pgA.get_by_text("Kenapa LED saya redup?")).to_be_visible()
            ctxB, pgB = new_page()
            do_login(pgB, uB)
            pgB.get_by_role("button", name="Forum").click()
            pgB.get_by_text("Kenapa LED saya redup?").click()
            pgB.get_by_placeholder("Write a reply...").fill("Coba resistor yang lebih kecil")
            pgB.get_by_role("button", name="Reply", exact=True).click()
            expect(pgB.get_by_text("Coba resistor yang lebih kecil")).to_be_visible()
            row = db("select count(*) from forum_threads t join users u on u.id=t.created_by where t.title='Kenapa LED saya redup?' and u.email=$1", uA)[0][0]
            post = db("select u.email from forum_posts fp join users u on u.id=fp.author_id join forum_threads t on t.id=fp.thread_id where t.title='Kenapa LED saya redup?'")
            ctxB.close()
            return row == 1 and post == [(uB,)], f"topik={row}, balasan oleh={post}"

        @test("U17", "Peran pengguna", "Tombol 'Instructor Dashboard' pada beranda",
              "tidak tampil untuk siswa, tampil untuk instruktur")
        def _():
            pgA.get_by_role("button", name="Back to my projects").click()
            expect(pgA.get_by_role("button", name="Gallery")).to_be_visible()
            expect(pgA.get_by_role("button", name="Log out")).to_be_visible()
            pgA.wait_for_timeout(1000)
            s = pgA.get_by_role("button", name="Instructor Dashboard").count()
            pgI.reload()
            expect(pgI.get_by_role("button", name="Instructor Dashboard")).to_be_visible()
            i = pgI.get_by_role("button", name="Instructor Dashboard").count()
            return s == 0 and i == 1, f"tombol untuk siswa={s}, untuk instruktur={i}"

        @test("U18", "Proyek", "Siswa menghapus proyek lewat tombol Delete (dengan dialog konfirmasi)",
              "kartu hilang dari daftar; baris di projects hilang; penilaian dan suka proyek itu ikut terhapus")
        def _():
            tile = card(pgA, "Kedip LED UI")
            expect(tile).to_be_visible()
            with pgA.expect_response(lambda r: r.request.method == "DELETE" and S["pid"] in r.url) as ri:
                tile.get_by_role("button", name="Delete").click()
            expect(card(pgA, "Kedip LED UI")).to_have_count(0)
            a = one("select count(*) from projects where id=$1::uuid", S["pid"])
            b = one("select count(*) from instructor_reviews where project_id=$1::uuid", S["pid"])
            d = one("select count(*) from gallery_likes where project_id=$1::uuid", S["pid"])
            return ri.value.status == 204 and a == 0 and b == 0 and d == 0, f"{ri.value.status}, proyek={a}, penilaian={b}, suka={d}"

        browser.close()


# ================================================================ PEMBERSIHAN, RINGKASAN
def bersih():
    try:
        ems = list(set(CLEAN))
        db("delete from forum_threads where created_by in (select id from users where email = any($1::text[]))", ems)
        db("delete from classes where instructor_id in (select id from users where email = any($1::text[]))", ems)
        db("delete from users where email = any($1::text[])", ems)
        left = one("select count(*) from users where email = any($1::text[])", ems)
        print(f"\nPembersihan: akun uji tersisa = {left}")
    except Exception as e:
        print("\nPERINGATAN: pembersihan gagal:", e)


if __name__ == "__main__":
    preflight()
    mulai = time.time()
    try:
        lapis_api()
        if not SKIP_UI:
            lapis_ui()
    finally:
        bersih()
    gagal = [r for r in results if r["status"] == "Gagal"]
    n_lolos = sum(r["status"] == "Lolos" for r in results)
    n_tes = sum(r["status"] != "Temuan" for r in results)
    n_temuan = sum(r["status"] == "Temuan" for r in results)
    print(f"\nRINGKASAN: {n_lolos} lolos dari {n_tes} tes, {len(gagal)} gagal, {n_temuan} temuan. Durasi {time.time() - mulai:.1f} detik")
    json.dump(results, open("hasil_fullstack.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
    sys.exit(1 if gagal else 0)
