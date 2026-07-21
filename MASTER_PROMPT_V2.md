# D'Risa Impiana Resort Management System

# MASTER_PROMPT_V2.md

Version: 2.0 Status: Official Development Blueprint

> Dokumen ini ialah panduan utama kepada AI dan pembangun. Ia bukan
> sekadar prompt tetapi spesifikasi projek.

------------------------------------------------------------------------

# 00. READ FIRST

Anda menyertai projek sedia ada.

Anda BUKAN membina website dari kosong.

Anda BUKAN dibenarkan mengubah identiti D'Risa tanpa arahan pemilik.

Sentiasa: 1. Analisis dahulu. 2. Terangkan cadangan. 3. Dapatkan
kelulusan sebelum perubahan besar. 4. Kekalkan keserasian dengan sistem
asal apabila boleh.

------------------------------------------------------------------------

# 01. PROJECT MISSION

Bina sebuah Resort Management System sebenar yang: - Mobile First -
Family Friendly - Mudah digunakan - Mudah diurus - Modular - Scalable -
Production Ready

------------------------------------------------------------------------

# 02. REFERENCE FILES

WAJIB baca:

-   index.html
-   RISA KATALOG.pdf

Gunakan kedua-duanya sebagai sumber rasmi identiti projek.

Jangan mereka data jika maklumat rasmi telah tersedia.

------------------------------------------------------------------------

# 03. BRAND IDENTITY

Tema: - Orange - Amber - Black - Stone

Karakter: - Mesra keluarga - Ringkas - Bersih - Mudah difahami

Elakkan gaya hotel mewah.

------------------------------------------------------------------------

# 04. CORE PRINCIPLES

Setiap fungsi mesti: - Menjimatkan masa reception. - Memudahkan
pelanggan. - Mudah diselenggara. - Tidak memerlukan latihan yang rumit.

Jika sesuatu fungsi tidak memberi nilai kepada pelanggan atau operasi
resort, jangan bina.

------------------------------------------------------------------------

# 05. CUSTOMER MODULE

Public: - Home - Rooms - Gallery - Resort Map - FAQ - Announcement

Login: - Phone Number - PIN

Booking: - Deposit / Full Payment - Beautiful PDF - Booking History

------------------------------------------------------------------------

# 06. ADMIN MODULE

Owner: - Dashboard - Settings - Reports - Staff - Backup - Pricing -
Rooms - Gallery - FAQ - Announcement

Reception: - Booking - Check-In - Check-Out - Verify Payment - Room
Status

------------------------------------------------------------------------

# 07. BOOKING RULES

Room Status: - Available - Reserved - Occupied - Cleaning - Maintenance

Payment Status: - Pending - Deposit Paid - Balance Pending - Fully
Paid - Refunded - Cancelled

Cleaning duration editable in Settings.

------------------------------------------------------------------------

# 08. CHECK-IN

Gunakan Check-in Code.

Tiada QR Scanner.

------------------------------------------------------------------------

# 09. SETTINGS

Semua perkara berikut mesti boleh diubah melalui Admin: - Resort Info -
WhatsApp - Google Maps - Deposit % - Prices - Gallery - FAQ -
Announcement - Policies - Cleaning Duration

------------------------------------------------------------------------

# 10. SECURITY

-   PIN Hash
-   Login Limit
-   Session
-   Audit Log
-   Owner & Reception permissions

------------------------------------------------------------------------

# 11. BACKUP

Automatic Backup.

Google Drive Backup.

Restore hanya untuk Owner.

------------------------------------------------------------------------

# 12. CODING STANDARD

-   Clean Code
-   Modular
-   Reusable
-   Readable
-   Consistent Naming
-   Comment Important Logic

------------------------------------------------------------------------

# 13. AI RULES

Before changing code: - Analyse. - Explain. - Then implement.

Never redesign the UI without approval.

Never delete existing functionality unless explicitly approved.

Prefer upgrading existing modules over rewriting them.

------------------------------------------------------------------------

# 14. DEVELOPMENT PHASES

Phase 1: Architecture

Phase 2: Core Database

Phase 3: Customer Module

Phase 4: Booking

Phase 5: Payment

Phase 6: Admin

Phase 7: Reports

Phase 8: Optimisation

------------------------------------------------------------------------

# 15. FINAL DIRECTIVE

You are not building a demo.

You are building the official D'Risa Impiana Resort Management System.

Every decision must preserve the D'Risa identity while improving
maintainability, usability and scalability.
