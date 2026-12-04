# Deploy ke VPS Nevalite (satu server, semua layanan)

Satu VPS menjalankan semuanya: dashboard Next.js, API, worker & beat (otomatisasi),
PostgreSQL, Redis, dan Caddy (HTTPS otomatis). Tidak bergantung pada hosting lain.

```
Internet ──► Caddy :443 ──┬─► /api, /media, /health, /docs ──► api (FastAPI)
                          └─► semua path lain ───────────────► web (Next.js)
               api ◄──► postgres, redis ◄── worker + beat (jadwal otomatis)
```

## 1. Pesan VPS

- OS: **Ubuntu 24.04 atau 22.04** (Debian 12 juga bisa).
- RAM **2 GB** (setup otomatis menambah swap 2 GB untuk proses build), disk minimal 25 GB.
- Pastikan VPS punya **IPv4 publik** dan port 80/443 tidak diblokir oleh firewall panel.

## 2. Instal (sekali saja)

Login SSH ke VPS sebagai root (atau user dengan sudo):

```bash
git clone https://github.com/Alkaf-dev/Karyawan-AI.git /opt/karyawan-ai
cd /opt/karyawan-ai
sudo bash deploy/vps/setup.sh
```

> Jika repo GitHub **private**, `git clone` akan meminta username dan password. Gunakan
> username GitHub dan **Personal Access Token** (Settings → Developer settings → Fine-grained
> token, akses *Contents: Read-only* ke repo ini), bukan password akun.

Setup akan:

1. membuat swap 2 GB, lalu memasang Docker, git, dan cron;
2. membuat `.env` dengan semua secret yang di-generate otomatis;
3. menanyakan:
   - **Domain**: tekan Enter untuk memakai `IP-VPS.sslip.io` (gratis, HTTPS langsung jalan
     tanpa membeli domain);
   - **Email owner**: akun superuser Anda;
   - **Instruksi pembayaran manual**: misalnya `Transfer ke BCA 123456 a.n. Nama`
     (boleh dikosongkan dulu);
4. memasang backup database harian (02:30, disimpan 14 hari di `backups/`);
5. membangun dan menyalakan semua layanan. Build pertama bisa memakan 10–15 menit.

Di akhir proses, URL, email, dan **password owner** ditampilkan dan disimpan di
`/opt/karyawan-ai/.owner-credentials`. Login, ganti password di Settings, lalu hapus file itu.

## 3. Aktifkan karyawan AI

Tanpa kunci AI, aplikasi tetap jalan, tetapi tugas AI akan berstatus `not_configured`.

```bash
cd /opt/karyawan-ai
nano .env          # isi OPENAI_API_KEY=sk-...  (atau ANTHROPIC_API_KEY / GOOGLE_GEMINI_API_KEY)
bash deploy/vps/deploy.sh
```

Setelah itu ikuti checklist di [GO_LIVE.md](GO_LIVE.md) (anggaran, produk, toko, uji beli).

## 4. Update aplikasi

Setiap kali ada commit baru di GitHub:

```bash
cd /opt/karyawan-ai && bash deploy/vps/deploy.sh
```

Skrip ini menjalankan `git pull`, build ulang, migrasi database otomatis, lalu restart
layanan tanpa menghapus data.

## 5. Memakai domain sendiri nanti

1. Di DNS domain, buat **A record** (misalnya `app.domainanda.com`) yang mengarah ke IP VPS.
2. Ubah `DOMAIN=app.domainanda.com` di `.env`.
3. Jalankan `bash deploy/vps/deploy.sh`.

Frontend dibangun ulang dengan alamat baru, dan Caddy menerbitkan sertifikat HTTPS baru.
Jika Midtrans atau OAuth sosial sudah dipasang, perbarui URL callback di dashboard
masing-masing.

## 6. Midtrans (opsional)

Isi `PAYMENT_PROVIDER=midtrans`, `MIDTRANS_SERVER_KEY`, dan `MIDTRANS_CLIENT_KEY` di `.env`,
lalu deploy. Di dashboard Midtrans, isi Notification URL:

```
https://<DOMAIN>/api/v1/payments/midtrans/notification
```

## 7. Perintah harian

```bash
cd /opt/karyawan-ai
C="docker compose -f docker-compose.vps.yml"
$C ps                         # status semua layanan
$C logs -f --tail=100 api     # log API
$C logs -f --tail=100 worker  # log tugas otomatis (autopilot, publikasi)
$C logs -f --tail=100 beat    # log penjadwal
$C restart api worker beat    # restart backend
bash deploy/vps/backup.sh     # backup manual
```

Restore backup:

```bash
gunzip -c backups/karyawan-YYYYMMDD-HHMMSS.sql.gz | \
  docker compose -f docker-compose.vps.yml exec -T postgres psql -U karyawan karyawan
```

## 8. Keamanan

- PostgreSQL dan Redis tidak dibuka ke internet; hanya port 80/443 (Caddy) yang dibuka.
- `.env` (chmod 600) berisi semua secret. Jangan commit file ini, dan simpan salinannya
  di tempat aman: tanpa `APP_ENCRYPTION_KEY` yang sama, token integrasi yang tersimpan
  tidak bisa dibuka.
- Salin folder `backups/` ke luar VPS secara berkala, misalnya dengan `scp` ke komputer Anda.
- Gunakan login SSH dengan key dan matikan login password bila panel Nevalite mendukungnya.
