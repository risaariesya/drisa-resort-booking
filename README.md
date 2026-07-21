# DRIMS — D'Risa Impiana Resort Management System

DRIMS Fasa 2 ialah modular monolith Flask dengan PostgreSQL sebagai satu-satunya
sumber data aplikasi. `MASTER_PROMPT_V2.md` ialah spesifikasi utama dan
`index.html` di akar projek kekal sebagai rujukan UI asal.

Status milestone: **Fasa 2 Core Complete**. Pemeriksaan pelepasan terakhir pada
21 Julai 2026 mengesahkan 12 ujian lulus, tiada Alembic schema drift, migration
database kosong berjaya, seed idempotent dan aplikasi boleh diakses melalui HTTP.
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
cleaning, maintenance dan seed idempotency.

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
