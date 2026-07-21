# Pemeriksaan pelepasan milestone Fasa 2

Dokumen ini merekodkan release gate bagi `phase-2-core-complete`. Ia tidak
memperkenalkan fungsi atau perubahan skema.

## Keputusan terakhir

Tarikh pemeriksaan: 21 Julai 2026.

| Pemeriksaan | Keputusan |
|---|---|
| Suite PostgreSQL penuh | 12/12 lulus |
| `flask db check` | Tiada upgrade operation baharu |
| Database kosong → Alembic head | Berjaya, revision `24392c63210d` |
| Jadual teras selepas migration | Tepat 21 jadual |
| Seed kali kedua | Tiada duplicate dan tiada data Owner ditimpa |
| Flask HTTP smoke test | `/`, `/tempahan`, `/admin/login` dan availability API HTTP 200 |

Seed preservation disahkan dengan mengubah nama dan harga Risa 1, peratus
deposit serta menggunakan PIN environment yang berbeza sebelum seed kedua.
Semua nilai sedia ada kekal dan jumlah rekod rasmi tidak bertambah.

## Arahan pemeriksaan berulang

```bash
docker compose up -d db
docker compose exec db createdb -U drims drims_test

TEST_DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims_test \
  .venv/bin/pytest -q

DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims \
  .venv/bin/flask --app run.py db check
```

Untuk membuktikan migration daripada kosong, gunakan database sementara:

```bash
docker compose exec db createdb -U drims drims_release_check

DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims_release_check \
  .venv/bin/flask --app run.py db upgrade

docker compose exec db dropdb -U drims drims_release_check
```

Smoke test aplikasi:

```bash
DATABASE_URL=postgresql+psycopg://drims:drims@127.0.0.1:5432/drims \
  .venv/bin/flask --app run.py run
```

Buka `http://127.0.0.1:5000/`, `/tempahan` dan `/admin/login`. Jangan memulakan
Fasa 3 jika mana-mana release gate di atas gagal.
