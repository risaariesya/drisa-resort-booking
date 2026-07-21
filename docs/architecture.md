# Seni bina DRIMS Fasa 2

Status dokumen: milestone Fasa 2 diterima dan dibekukan sebelum pembangunan
Fasa 3. Revision skema rasmi ialah `24392c63210d`.

DRIMS menggunakan modular monolith: satu aplikasi Flask, satu skema Alembic dan
satu database PostgreSQL. Ini mengekalkan transaksi booking sebagai satu unit
atomik sambil memisahkan domain untuk pengembangan kemudian.

```text
Pelanggan / Reception / Owner
              |
      Flask blueprints + CSRF
     public | auth | admin
              |
         Service layer
 auth | booking | payments | operations | availability | settings
              |
 SQLAlchemy unit-of-work + Alembic migrations
              |
 PostgreSQL 17
 GiST exclusion | advisory locks | immutable-ledger triggers
```

Blueprint mengurus HTTP sahaja. Semua transition, permission operasi,
snapshot, availability dan lejar berlaku dalam service layer. PostgreSQL ialah
sempadan terakhir untuk pertindihan tarikh dan rekod append-only.

Struktur ini sengaja belum dipecahkan kepada microservices. Integrasi payment,
notification, Google Drive dan reporting boleh ditambah melalui adapter/service
baharu tanpa memecahkan transaksi teras sekarang.
