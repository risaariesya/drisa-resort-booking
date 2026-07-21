# PHASE 3A/3A.1 — Customer Foundation dan Hardening

PHASE 3A menambah lapisan paparan pelanggan tanpa migration atau perubahan pada
backend teras Fasa 2. Data bilik terus menggunakan `rooms`, `room_types`,
`amenities` dan `room_amenities`. Kandungan awam tambahan menggunakan rekod JSON
dalam jadual `settings` sehingga CRUD kandungan dibina pada fasa kemudian.

## Route awam

| Route | Sumber data |
|---|---|
| `/` | bilik aktif dan Settings |
| `/bilik` | semua bilik aktif dalam PostgreSQL |
| `/bilik/<room_uuid>` | detail, media dan kemudahan bilik |
| `/galeri` | media bilik dan `content.gallery` |
| `/peta-resort` | `resort.map_markers` |
| `/faq` | `content.faq` |
| `/pengumuman` | `content.announcement` |

## Kontrak Settings

- `content.featured_room_codes`: senarai kod bilik seperti `RISA-1`.
- `content.hero_headline` dan `content.hero_subtitle`: kandungan hero; subtitle
  menyokong token `{room_count}`.
- `content.resort_intro_title` dan `content.resort_intro_body`: teks pengenalan.
- `content.home_stats`: statistik home menggunakan `source` yang diluluskan atau
  `value` tetap bersama `label`.
- `content.footer_description`, `content.whatsapp_cta_title` dan
  `content.whatsapp_cta_body`: copy footer serta CTA.
- `content.facilities`: senarai objek `code`, `name`, `description`, `icon`,
  `active`.
- `content.gallery`: senarai objek `title`, `caption`, `category`,
  `category_label`, `path`, `alt`, `active`.
- `content.faq`: senarai objek `question`, `answer`, `active`.
- `content.announcement`: objek `title`, `message`, `level`, `active`.
- `resort.map_markers`: senarai objek `id`, `x`, `y`, `label`, `type`,
  `room_code`, `description`, `active`. Nilai `x` berada antara 0–100 dan `y`
  antara 0–140 mengikut `viewBox` SVG. Koordinat marker tidak berada dalam
  template.
- `contact.google_maps_embed_url`: URL HTTPS Google Maps untuk iframe.
- `contact.google_maps_url`: URL HTTPS Google Maps untuk pautan luaran.
- `contact.whatsapp` dan `contact.whatsapp_message`: nombor serta mesej CTA.

Kunci yang belum dikonfigurasi tidak menghasilkan data rekaan. UI menggunakan
placeholder gambar atau empty state. Nama fail media boleh ditukar melalui
nilai database tanpa menyentuh template.

## Had fasa

Butang tempahan ialah disabled state sehingga fasa tempahan pelanggan
diluluskan. PHASE 3A tidak menambah login, register, aliran booking, payment
atau customer dashboard. Route legacy Fasa 2 tidak dipadam kerana core tersebut
telah dibekukan, tetapi dilindungi feature flag dan tiada halaman PHASE 3A
memaut kepadanya.

## Hardening PHASE 3A.1

- `FEATURE_CUSTOMER_BOOKING_ENABLED=false` ialah nilai selamat dan lalai.
- PHASE 3B menggantikan route akaun lama dengan `/daftar` dan `/log-masuk`.
  `/login` serta `/register` kini memulangkan 404.
- `/tempahan` kekal memaparkan “Akan Datang”; POST ditolak oleh server dan
  `/api/availability` memulangkan 404 semasa booking flag dimatikan.
- Template pelanggan menerima view model yang whitelist field awam sahaja.
- Semua Settings halaman dimuatkan secara pukal dan dicache untuk satu request.
- Galeri menggunakan pagination lapan item dan satu placeholder bagi setiap
  bilik jika media sebenar belum tersedia.
- Kandungan hero, pengenalan, tagline, statistik, kemudahan, footer, Maps dan
  WhatsApp datang daripada PostgreSQL dan seed tidak menimpa perubahan sedia ada.
- Production memerlukan secret sekurang-kurangnya 32 aksara, debug dimatikan,
  cookie secure serta header CSP/HSTS/pelayar.
