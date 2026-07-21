# Skema PostgreSQL DRIMS Fasa 2

Baseline migration: `24392c63210d_phase_2_core_schema.py`.

Milestone Fasa 2 dibekukan pada revision ini. Sebelum perubahan Fasa 3 dibuat,
release gate dalam `phase-2-release-checklist.md` mesti kekal lulus.

## Identiti dan permission

- `resorts` 1—N `settings`, `room_types`, `rooms`, `amenities`, `bookings`.
- `users` N—N `roles` melalui `user_roles`; assignment boleh direvoke.
- Entiti konfigurasi yang boleh dibuang menggunakan `deleted_at` dan
  `deleted_by_id`; nombor telefon/e-mel aktif menggunakan partial unique index.

## Booking dan inventori

- `bookings` 1—N `booking_items`; setiap item mempunyai snapshot bilik/harga.
- `booking_items` 1—1 `room_allocations` untuk julat `[start_date, end_date)`.
- GiST exclusion constraint menolak dua allocation aktif yang bertindih.
- `maintenance_blocks` mempunyai exclusion constraint sendiri dan paired
  database trigger bagi konflik silang dengan allocation, termasuk concurrency.
- `booking_status_history` ialah sejarah append-only bagi state machine booking.

## Bayaran dan operasi

- `bookings` 1—N `payment_transactions` dan `payment_status_history`.
- Amaun menggunakan `BIGINT` sen. Payment, refund dan adjustment ialah baris
  baharu; update/delete ditolak oleh trigger PostgreSQL.
- `checkin_credentials` 1—1 booking dan menyimpan HMAC, bukan kod mentah.
- `stays` merekod check-in/out setiap booking item.
- Check-out menghasilkan `cleaning_tasks`; perubahan bilik direkod dalam
  `room_status_events`.
- `audit_logs`, semua status history dan room events dilindungi sebagai
  append-only.

## Strategi migration

Database baharu dibina dengan `flask db upgrade` kemudian `flask seed`.
Jangan gunakan `db.create_all()` atau ubah skema secara manual. Migration mesti
boleh dinaik taraf dari kosong, mempunyai downgrade yang munasabah, dan lulus
`flask db check` serta suite PostgreSQL sebelum deployment.
