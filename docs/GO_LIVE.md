# Panduan Go-Live: Otomatis & Menghasilkan Uang

Dokumen ini menjelaskan cara menjalankan Karyawan AI sebagai produk yang siap pakai,
berjalan otomatis, dan menerima pembayaran.

## 1. Dua aliran uang

| Aliran | Siapa membayar | Ke mana uang masuk | Tercatat di |
| --- | --- | --- | --- |
| **Langganan SaaS** | Pengguna yang mendaftar di `/register` | Rekening/merchant Anda (operator platform) | `/billing` (panel admin) |
| **Toko produk digital** | Pembeli produk sebuah bisnis | Pemilik bisnis tersebut | `/monetization` → tab *Store & orders*, plus ledger keuangan |

Pesanan berstatus `paid` hanya jika:

- notifikasi Midtrans dengan **tanda tangan SHA-512 valid** dan **nominal yang cocok**, atau
- konfirmasi manual oleh pemilik (bisnis) atau superuser (langganan).

Saat lunas, sistem otomatis:

- **Produk**: membuat `ProductSale` (completed) + `RevenueRecord` berstatus `actual`,
  mengirim notifikasi, dan menampilkan tombol unduh di halaman pesanan pembeli.
- **Langganan**: mengaktifkan/memperpanjang paket selama `interval_days` (default 30 hari).

Konfirmasi ganda aman: pendapatan tidak tercatat dua kali.

## 2. Paket & batasan

Paket bawaan (dibuat sekali saat startup, lalu bisa diubah):

| Paket | Harga | Bisnis | Plafon anggaran AI/bulan | Autopilot harian |
| --- | --- | --- | --- | --- |
| Free | Rp0 | 1 | $1 | Tidak |
| Starter | Rp99.000 / 30 hari | 3 | $10 | Ya |
| Pro | Rp299.000 / 30 hari | 10 | $40 | Ya |

- Pendaftar baru mendapat trial `TRIAL_PLAN_KEY` selama `TRIAL_DAYS` hari.
- Batasan ditegakkan di server: membuat bisnis, mengatur anggaran AI (melindungi kunci
  OpenAI Anda dari pemakaian berlebih), menjalankan autopilot, dan penjadwalan harian.
- Akun superuser (pemilik platform) tidak dibatasi dan tidak ditagih.
- Ubah harga/batasan (sebagai superuser):
  `PATCH /api/v1/billing/admin/plans/{key}` dengan body
  `{"price": 149000, "limits": {"max_businesses": 5, "max_ai_budget_usd": "20", "autopilot": true}}`.
- Langganan yang habis otomatis turun ke Free; pengingat dikirim 3 hari sebelumnya.

## 3. Metode pembayaran

### Manual (gratis, default)

`PAYMENT_PROVIDER=manual`. Pembeli melihat instruksi transfer/QRIS, lalu Anda menekan
**Confirm paid** setelah dana masuk.

- Langganan memakai `MANUAL_PAYMENT_INSTRUCTIONS`.
- Toko produk memakai *Payment instructions* di pengaturan toko setiap bisnis,
  dengan fallback ke `MANUAL_PAYMENT_INSTRUCTIONS`.

### Midtrans (otomatis, biaya per transaksi)

1. Daftar di dashboard Midtrans, lalu mulai dari **Sandbox**.
2. Isi `.env`:
   ```
   PAYMENT_PROVIDER=midtrans
   MIDTRANS_SERVER_KEY=SB-Mid-server-...
   MIDTRANS_CLIENT_KEY=SB-Mid-client-...
   MIDTRANS_IS_PRODUCTION=false
   ```
3. Di dashboard Midtrans → *Settings → Payment → Notification URL*, isi:
   `https://<API_DOMAIN>/api/v1/payments/midtrans/notification`
4. Uji satu pembelian di sandbox, pastikan statusnya berubah menjadi *Lunas*, lalu
   ganti ke kunci produksi dan set `MIDTRANS_IS_PRODUCTION=true`.

Midtrans hanya menerima **IDR**, jadi pastikan produk dan paket memakai mata uang IDR.

**Penting:** uang Midtrans masuk ke akun merchant Anda. Karena itu Midtrans hanya dipakai
untuk langganan dan untuk produk milik bisnis superuser. Produk milik pelanggan SaaS selalu
memakai instruksi manual, supaya uang pembeli langsung masuk ke rekening pelanggan itu.

## 4. Otomatisasi (Redis + worker + beat)

`docker-compose.prod.yml` menjalankan `api`, `worker`, `beat`, `postgres`, `redis` dan
`caddy`. Dengan `AUTONOMY_ENABLED=true`, jadwal berikut berjalan sendiri (UTC):

| Jadwal | Tugas |
| --- | --- |
| Setiap 5 menit | Publikasi postingan sosial terjadwal |
| Setiap 10 menit | Scheduled jobs |
| Setiap jam (menit 15) | Kedaluwarsakan pesanan tertunda, turunkan langganan habis, kirim pengingat |
| 04:30 setiap hari | Rencanakan & jalankan autopilot konten untuk bisnis yang mengaktifkannya (dan paketnya mengizinkan) |
| 05:30 setiap hari | Operasi harian agen |
| Senin 06:00 | Laporan eksekutif mingguan |

Render free tier tidak menjalankan worker/beat, jadi di sana tidak ada jadwal otomatis.
Untuk produksi otomatis, gunakan VPS (misalnya Oracle Cloud Always Free) dengan
`deploy/oracle/`.

## 5. Langkah deploy (VPS / Oracle)

```bash
cp deploy/oracle/env.production.example .env
# Isi semua CHANGE_ME: secret, password DB/Redis, password owner, instruksi pembayaran.
# Tambahkan OPENAI_API_KEY (atau provider lain) agar karyawan AI bisa bekerja.
bash deploy/oracle/deploy.sh
```

API menolak start di `APP_ENV=production` jika `APP_SECRET_KEY` lemah,
`FIRST_OWNER_PASSWORD` masih default, atau `PAYMENT_PROVIDER=midtrans` tanpa kunci.

Frontend (Vercel/cPanel): set `NEXT_PUBLIC_API_URL=https://<API_DOMAIN>/api/v1`, lalu build.
Pastikan `APP_FRONTEND_URL` di backend menunjuk ke domain frontend, karena tautan toko dan
pesanan dibangun dari nilai itu.

## 6. Checklist go-live

- [ ] `.env` produksi terisi, tidak ada `CHANGE_ME`.
- [ ] Kunci provider AI terisi; uji satu tugas AI dari `/command`.
- [ ] Login sebagai owner, buat bisnis, atur anggaran bulan ini.
- [ ] `/monetization` → *Products*: buat produk (harga IDR + delivery URL).
- [ ] *Store & orders*: isi instruksi pembayaran, centang *Store is open*, tekan *Publish* pada produk.
- [ ] Buka tautan toko di jendela incognito, lakukan pembelian uji, konfirmasi, lalu cek ledger.
- [ ] `/register` di incognito: daftar akun uji, upgrade paket, konfirmasi di `/billing`.
- [ ] Aktifkan autopilot bisnis (policy `autopilot.enabled`), pastikan `AUTONOMY_ENABLED=true`,
      dan cek log `beat`/`worker` keesokan harinya.
- [ ] Tempel tautan toko di bio sosial dan CTA konten.

## 7. Batasan yang perlu diketahui

- Email belum diimplementasikan: pembeli memakai tautan halaman pesanan (ditampilkan setelah
  checkout) untuk mengakses produk. Sarankan pembeli menyimpan tautan itu.
- Belum ada penagihan berulang otomatis (kartu tersimpan). Langganan bersifat prabayar per
  periode, dengan pengingat perpanjangan.
- Pendapatan langganan SaaS dilaporkan di panel `/billing`, tidak di ledger bisnis.
