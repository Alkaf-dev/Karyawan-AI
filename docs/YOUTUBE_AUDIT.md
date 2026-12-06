# Audit YouTube API — panduan dan isian formulir

Tujuan audit: setelah lolos, video yang diunggah Karyawan AI tidak lagi terkunci **Private**, sehingga bisa langsung
**Publik** atau **terjadwal** otomatis.

- Formulir: **https://support.google.com/youtube/contact/yt_api_form**
  (judulnya "YouTube API Services – Audit and Quota Extension Form")
- Biaya: gratis. Lama proses: biasanya 1–4 minggu. Google bisa membalas lewat email untuk meminta perbaikan.
- Jawaban formulir ditulis dalam **bahasa Inggris** karena peninjau Google memakai bahasa Inggris. Bagian di bawah
  sudah siap disalin.

## Yang perlu disiapkan dulu

1. **Nomor proyek Google Cloud**: buka https://console.cloud.google.com, pastikan proyek **Karyawan AI** terpilih,
   lalu klik **Dashboard**; nomor proyek (Project number) ada di kartu "Project info".
2. **Akun demo untuk peninjau**: daftar akun baru di https://174-128-205-170.sslip.io/register memakai email lain
   (misalnya email cadangan Anda), lalu catat email dan kata sandinya. Jangan berikan akun pemilik.
3. **Video rekaman layar (screencast)** 3–5 menit, diunggah ke YouTube sebagai **Tidak publik (Unlisted)**.
   Rekam dengan Snipping Tool Windows (tombol rekam) atau Xbox Game Bar (`Win + Alt + R`). Urutan yang direkam:
   1. Buka aplikasi dan login.
   2. Menu **Social Channels** → tunjukkan tulisan persetujuan Persyaratan Layanan YouTube di kartu YouTube.
   3. Klik **Connect** → tunjukkan layar izin Google sampai semua izin terlihat → **Lanjutkan**.
   4. Kembali ke aplikasi: status YouTube **Connected**, statistik channel tampil.
   5. Menu **Content Studio** → buka satu proyek video → tunjukkan video, thumbnail, judul dan deskripsi.
   6. Menu **Approvals** → setujui unggahan → buka YouTube Studio dan tunjukkan video yang masuk.
   7. Kembali ke **Social Channels** → klik **Disconnect** → buka https://myaccount.google.com/permissions dan
      tunjukkan cara mencabut akses.
   8. Buka halaman **/privacy** dan **/terms** sebentar.

## Isian formulir (salin ke formulir)

**Organization / Developer name:** Nusantara AI Stories (individual developer)

**Website:** https://174-128-205-170.sslip.io

**Privacy policy URL:** https://174-128-205-170.sslip.io/privacy

**Terms of service URL:** https://174-128-205-170.sslip.io/terms

**Contact email:** *(email Anda — isi sendiri di formulir)*

**Google Cloud project number:** 350661868861 (Project ID: karyawan-ai-516904)

**API client name:** Karyawan AI

**APIs used:** YouTube Data API v3, YouTube Analytics API

**Is the API client used by people outside your organization?**
Yes — it is a small web application where business owners sign in and connect their own YouTube channel.
Each user can only access the channel they authorized.

**Describe your API client and how it uses YouTube API Services:**

> Karyawan AI is a web application that helps small creators produce and publish educational videos about
> Indonesian history and culture. The user writes or approves a script in the app; the app produces narration,
> illustrations and a video file. When the user connects their own YouTube channel with OAuth, the app:
>
> 1. Uploads the finished video to the user's channel (videos.insert) with the title, description, tags,
>    category and language the user reviewed, sets the custom thumbnail (thumbnails.set), and declares
>    altered/synthetic content (status.containsSyntheticMedia = true) because narration and images are
>    AI-assisted.
> 2. Lets the user edit metadata, change visibility or schedule a publish time for videos it uploaded
>    (videos.update) and adds uploads to the user's own playlist (playlists.list/insert, playlistItems.list/insert).
> 3. Updates the channel description and keywords when the owner asks (channels.update, brandingSettings).
> 4. Shows the owner their own channel and video statistics and monetization readiness in a dashboard
>    (channels.list, YouTube Analytics reports for the authorized channel only).
>
> Publishing requires the channel owner's explicit approval in the app, unless the owner turns on
> auto-publishing for YouTube themselves in the app settings.

**How do users interact with YouTube data in your client?**

> Only the authenticated channel owner (and team members they invite to their business workspace) can see
> that channel's statistics. Data is never shown to other users, never sold or shared with third parties and
> never used for advertising.

**Data storage and retention:**

> OAuth tokens are stored encrypted on our server. Channel and video statistics obtained from the API are
> refreshed every day while the channel is connected. When the user disconnects, the tokens are deleted
> immediately and all stored YouTube API data for that channel is deleted within 30 days. Users can revoke
> access at any time from the app or from https://myaccount.google.com/permissions.

**Scopes requested and why:**

> - `youtube.upload` — upload the user's videos and thumbnails.
> - `youtube` — edit metadata/visibility of videos the app uploaded, manage the user's playlists and channel
>   description at the owner's request.
> - `youtube.readonly` — read the user's channel details and list of uploads for the dashboard.
> - `yt-analytics.readonly` — show views, watch time and audience retention to the owner.
> - `yt-analytics-monetary.readonly` — show estimated revenue to the owner once their channel is monetized.

**Quota / reason for the request** (di formulir, Bagian 1 pilih opsi pertama: "Menyelesaikan audit kepatuhan
untuk meminta kuota tambahan"; di Bagian 5 pilih volume "Kurang dari 1.000 permintaan per hari" dan kuota
"Tidak ada perubahan/Kuota default"):

> The main goal of this request is to pass the compliance audit so that videos uploaded through our client are
> no longer locked as private. The default quota of 10,000 units/day is sufficient for our usage (a few
> uploads per day plus a daily statistics refresh), so no quota increase is needed at this time.

**Demo account for reviewers:** *(email dan kata sandi akun demo dari langkah persiapan 2)*

**Screencast URL:** *(link video Tidak publik dari langkah persiapan 3)*

## Setelah formulir dikirim

- Cek email dari Google (termasuk folder Spam). Kalau mereka meminta perbaikan, teruskan isinya ke Claude.
- Selama menunggu, aplikasi tetap mengunggah otomatis sebagai **Private**; ubah ke **Publik** di YouTube Studio.
- Kalau nanti pakai domain sendiri (misalnya `karyawan.bysherzad.web.id`), perbarui alamat di Google Cloud
  (Branding dan redirect URI) dan di formulir.
