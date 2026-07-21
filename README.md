# DRIMS — D'Risa Impiana Resort Management System

DRIMS ialah modular monolith Flask dengan PostgreSQL sebagai satu-satunya sumber
data aplikasi. `MASTER_PROMPT_V2.md` ialah spesifikasi utama dan `index.html` di
akar projek kekal sebagai rujukan UI asal.

Status milestone: **Fasa 2 Core Complete**. Pemeriksaan pelepasan terakhir pada
21 Julai 2026 mengesahkan 12 ujian teras Fasa 2 lulus, tiada Alembic schema
drift, migration database kosong berjaya, seed idempotent dan aplikasi boleh
diakses melalui HTTP.
Senarai semak boleh diulang di
[`docs/phase-2-release-checklist.md`](docs/phase-2-release-checklist.md).

## Skop teras Fasa 2

- 13 bilik rasmi daripada `RISA KATALOG.pdf`; konflik Risa 3 kekal ditanda.
- Role `OWNER`, `RECEPTION` dan `CUSTOMER`; tiada role Admin berasingan.
- Booking, payment dan room status berasingan dengan transition service yang sah.
- Snapshot pelanggan, bilik, harga, deposit, polisi dan jumlah pada booking.
- `room_allocations` dengan PostgreSQL GiST exclusion constraint; checkout
  bersifat eksklusif (`[checkin, checkout)`).
- Maintenance dan allocation saling menghalang melalui constraint/trigger
  transaksi serta advisory lock per bilik.
- Lejar bayaran integer sen yang append-only; refund ialah transaksi baharu.
- Kod check-in unik disimpan sebagai HMAC, aliran check-in/check-out dan cleaning.
- Alembic/Flask-Migrate; aplikasi tidak menggunakan `db.create_all()`.

Payment gateway, Google Drive, content CRUD, advanced report dan ciri Fasa 3
tidak dilaksanakan dalam fasa ini.

## PHASE 3A — Customer Foundation

Asas pelanggan awam kini merangkumi home, senarai/detail bilik, galeri, peta
SVG resort, FAQ dan pengumuman. Bilik, harga, kapasiti, kemudahan bilik dan
gambar datang daripada PostgreSQL. Kandungan pilihan, marker peta, Google Maps
dan WhatsApp dibaca daripada `settings`; halaman memaparkan empty state atau
placeholder yang selamat apabila tetapan belum lengkap.

Route pelanggan:

- `/`
- `/bilik` dan `/bilik/<room_uuid>`
- `/galeri`
- `/peta-resort`
- `/faq`
- `/pengumuman`

Semua tindakan tempahan pada UI PHASE 3A dinyahaktifkan. Login, register,
booking, payment dan customer dashboard tidak dikembangkan dalam fasa ini.
Rujuk [`docs/phase-3a-customer-foundation.md`](docs/phase-3a-customer-foundation.md)
untuk kontrak kandungan Settings.

## PHASE 3A.1 — Remediation & Hardening

Route `/login`, `/register`, `/tempahan` dan `/api/availability` dikawal pada
server oleh `FEATURE_CUSTOMER_BOOKING_ENABLED`. Nilai lalai ialah `false` dan
mesti kekal begitu sehingga PHASE 3B diluluskan. POST pelanggan ditolak sebelum
sebarang user, booking atau allocation boleh diwujudkan; GET memaparkan halaman
mesra “Akan Datang” atau respons API 404.

Kandungan awam menggunakan read model ber-whitelist, Settings bulk loader dan
cache aras request. Home dan semua halaman bilik tidak menerima model database
mentah. Kandungan utama resort datang daripada PostgreSQL melalui seed
insert-if-missing. Galeri memaparkan satu placeholder per bilik dan maksimum
lapan item setiap halaman.

Baseline production termasuk validasi startup secret/debug, cookie selamat,
CSP, HSTS untuk production HTTPS, header pelayar, rate limit asas, fallback
imej tanpa inline script dan cache panjang hanya untuk aset ber-versi. Rate
limiter semasa adalah per-process; deployment multi-worker hendaklah beralih
kepada stor kongsi dalam fasa operasi akan datang.

## Menjalankan PostgreSQL untuk development

Keperluan: Python 3.9+ dan Docker dengan Compose.

```bash
docker compose up -d db
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/flask --app run.py db upgrade
.venv/bin/flask --app run.py seed
.venv/bin/flask --app run.py run
```

Sebelum digunakan di luar development, ubah `SECRET_KEY`,
`CHECKIN_CODE_SECRET`, `ADMIN_PHONE` dan `ADMIN_PIN` dalam `.env`.
Tetapkan `DRIMS_ENV=production`, kekalkan `FLASK_DEBUG=0` dan gunakan HTTPS.

- Aplikasi pelanggan: `http://127.0.0.1:5000/`
- Panel staf: `http://127.0.0.1:5000/admin/login`

Semua perubahan skema baharu mesti dibuat sebagai migration:

```bash
.venv/bin/flask --app run.py db migrate -m "penerangan perubahan"
.venv/bin/flask --app run.py db upgrade
```

Seed bersifat insert-if-missing. Ia selamat dijalankan semula dan tidak menimpa
harga, nama bilik, konflik, PIN atau tetapan yang telah diubah Owner.

## Ujian PostgreSQL

```bash
docker compose exec db createdb -U drims drims_test
TEST_DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims_test \
  .venv/bin/pytest -q
```

Suite ini termasuk migration database kosong, double-booking database,
concurrency sebenar, state machine, payment/refund, permission, check-in/out,
cleaning, maintenance, seed idempotency dan smoke test UI pelanggan.

Pemeriksaan schema drift sebelum release:

```bash
DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims \
  .venv/bin/flask --app run.py db check
```

## Media placeholder

Fail sebenar boleh dimasukkan kemudian di:

```text
public/images/rooms/
public/images/facilities/
public/images/gallery/
```

Laluan empat gambar setiap bilik serta imej laman disimpan dalam database dan
boleh ditukar Owner tanpa mengubah kod utama.
