# ADR-004 — Customer Identity

- Status: Accepted
- Date: 2026-07-21
- Authority: `MASTER_PROMPT_V2.md` dan pelan PHASE 3B yang diluluskan

## Context

PHASE 3B memerlukan identiti pelanggan yang stabil sebelum booking, payment dan
customer history dibina. Skema Fasa 2 sudah menyediakan `users`, `roles`,
`user_roles`, hash PIN, kiraan kegagalan, masa lock, versi PIN dan audit log.
Perubahan skema atau migration baharu tidak diperlukan.

Booking dan availability awam mesti kekal tidak aktif. Dashboard hanya boleh
membaca booking sedia ada yang telah dikaitkan kepada pelanggan oleh
`bookings.customer_id`.

## Decision

### Identity and canonical routes

- Identiti pelanggan ialah nombor telefon Malaysia yang unik.
- Login hanya menerima nombor telefon dan PIN; e-mel serta username tidak
  diterima.
- Route canonical ialah `/daftar`, `/log-masuk`, `/lupa-pin`, `/akaun`,
  `/akaun/profil` dan `/akaun/tukar-pin`.
- `/login` dan `/register` tidak didaftarkan sebagai route pelanggan.
- Akaun pelanggan dan public booking menggunakan feature flag berasingan:
  `FEATURE_CUSTOMER_ACCOUNTS_ENABLED` dan
  `FEATURE_CUSTOMER_BOOKING_ENABLED`.

### Phone and PIN

- Telefon dinormalisasi kepada country code `60` dan divalidasi sebagai nombor
  Malaysia pada server.
- PIN pelanggan tepat empat digit.
- `0000`, `1111`, `1234` serta empat digit terakhir telefon ditolak.
- PIN hanya disimpan sebagai PBKDF2 hash melalui Werkzeug.
- Menukar PIN memerlukan PIN semasa, PIN baharu dan pengesahan PIN baharu.
- `pin_changed_at` menjadi versi credential untuk membatalkan session lama.

### Login protection

- Lima kegagalan berturut-turut mengunci akaun selama satu minit.
- Selepas lock, UI menawarkan pautan “Lupa PIN”.
- PHASE 3B tidak menghantar OTP atau e-mel. `/lupa-pin` hanya mengarahkan
  pelanggan menghubungi pihak resort.
- Akaun staf ditolak sebelum PIN disemak oleh aliran pelanggan. Staf kekal
  menggunakan `/admin/login`.
- Rate limit route melengkapkan account lock; ia bukan pengganti account lock.

### Session

- Session ialah cookie Flask yang ditandatangani dan menggunakan perlindungan
  `Secure` dalam production, `HttpOnly` serta `SameSite=Lax`.
- Session pelanggan biasa tidak persistent dan tamat selepas dua jam tidak
  aktif secara lalai.
- “Ingat saya” menghasilkan session persistent dengan timeout 30 hari secara
  lalai.
- Kedua-dua nilai boleh dikonfigurasi tanpa perubahan skema.
- Setiap request mengesahkan user aktif, timeout dan versi `pin_changed_at`.

### Authorization and ViewModel boundary

- `customer_required` hanya membenarkan role `CUSTOMER` yang bukan staf.
- Route akaun tidak menerima user ID; identiti sentiasa datang daripada session.
- Dashboard hanya membaca booking akan datang milik `current_user.id`.
- Booking selesai, booking pelanggan lain dan booking tanpa `customer_id` tidak
  dipaparkan sebagai upcoming booking.
- Template dashboard dan profil hanya menerima
  `CustomerDashboardViewModel`, `CustomerProfileViewModel` dan
  `UpcomingBookingViewModel`. SQLAlchemy model tidak dihantar kepada template.
- ViewModel melakukan pemformatan telefon, tarikh, status dan wang pada server.

## Alternatives considered

- E-mel/username ditolak kerana bercanggah dengan spesifikasi login telefon.
- OTP SMS, WhatsApp dan e-mel ditangguhkan kerana memerlukan provider serta
  menambah permukaan keselamatan.
- Jadual session server-side baharu ditolak kerana skema sedia ada mencukupi dan
  PHASE 3B tidak membenarkan perubahan core tanpa bug terbukti.
- Mengaktifkan `FEATURE_CUSTOMER_BOOKING_ENABLED` bersama akaun ditolak supaya
  booking/payment tidak terbuka secara tidak sengaja.
- Menghantar model ORM terus kepada Jinja ditolak untuk mengelakkan kebocoran
  field dalaman dan query lazy yang tidak dijangka.

## Consequences

- Pelanggan boleh mendaftar, login, mengurus nama/PIN dan melihat ringkasan
  booking akan datang tanpa membina aliran booking.
- Telefon tidak boleh ditukar sendiri; perubahan memerlukan proses operasi
  resort pada fasa pentadbiran yang sesuai.
- Pemulihan PIN masih manual.
- Rate limiter semasa adalah per-process dan perlu menggunakan stor kongsi jika
  aplikasi diskalakan kepada beberapa worker.
- `users.email` kekal dalam skema untuk kegunaan staf/masa hadapan tetapi tidak
  digunakan oleh pendaftaran atau login pelanggan.
