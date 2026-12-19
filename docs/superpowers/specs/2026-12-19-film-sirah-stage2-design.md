# Film Sirah tahap 2: rakit video dan unggah ke YouTube otomatis

Disetujui pemilik 2026-12-19 ("gas, kerjakan, tinjau otomatis aja"; tinjauan rancangan/rencana dilakukan sendiri, persetujuan naskah oleh ustadz tetap manual).

## Maksud

Pemilik hanya meninjau naskah bersama ustadz dan membuat klip di Google Flow. Begitu klip terakhir satu episode
masuk, karyawan AI merakit video lengkap dengan suara narator dan mengunggahnya ke YouTube sebagai Publik.

## Tujuan / bukan tujuan

- Tujuan: rakit otomatis (klip + narasi AI), unggah otomatis (publik, dibuat untuk anak, konten AI), kabar di
  Telegram dan halaman Film Sirah, tombol coba lagi bila gagal, karyawan editor/voice-over/YouTube tampak bekerja di kantor.
- Bukan tujuan: Shorts, thumbnail khusus, Veo API, persetujuan naskah otomatis.
- Anti-tujuan: video tayang dua kali; video tayang tanpa naskah yang disetujui; klip yang belum disetujui ikut dirakit.

## Batasan

- Server 2 CPU / 2 GB: FFmpeg dijalankan dengan prioritas rendah, satu episode sekaligus.
- Audit YouTube API belum disetujui: YouTube mengunci unggahan menjadi Private. Aplikasi tetap meminta Publik dan
  mencatat status yang dikembalikan YouTube.
- Konten anak wajib `selfDeclaredMadeForKids = true` (COPPA).
- Klip Flow sudah membawa suara dialog dan suasana; narator ditumpuk di atasnya.

## Pendekatan

1. **Langsung di layanan film (dipilih).** Tugas Celery `publish_film_episode` dipicu saat episode menjadi
   `clips_complete`; layanan perakit memakai FFmpeg dan TTS yang sudah ada; pengunggah memakai adaptor YouTube yang
   sudah ada. Sederhana, terkendali, mudah diuji.
2. Lewat jalur SocialPost/PublishingJob. Mendapat jadwal dan antrean bawaan, tetapi membawa QA dan aturan persetujuan
   konten umum yang tidak cocok untuk episode yang sudah ditinjau ustadz, dan tidak mendukung tanda dibuat-untuk-anak.
3. Agen umum (task executor) yang memutuskan sendiri. Terlalu longgar untuk langkah yang pasti.

## Rancangan

- Episode mendapat kolom: `video_status` (none | assembling | uploading | retrying | published | failed; retrying = menunggu dicoba ulang otomatis, tombol coba lagi disembunyikan), `video_error`,
  `video_url`, `youtube_video_id`, `youtube_privacy`, `published_at`.
- **Pemicu:** saat klip terakhir masuk (`upload_clip` → `clips_complete`) tugas diantrikan. Bila episode sudah punya
  `youtube_video_id`, tidak diunggah ulang otomatis; pemilik diberi kabar.
- **Narasi:** tiap adegan yang punya narasi dibuatkan suara (OpenAI TTS, suara `film_narrator_voice`, gaya pencerita
  tenang). Suara diletakkan di detik awal adegannya (+0,3 dtk); yang lebih panjang dari 7,5 dtk dipercepat (atempo, maks 1,3×).
- **Rakit:** klip disambung berurutan, dinormalkan ke 1280×720 30 fps H.264/AAC; suara klip diredam otomatis saat
  narator bicara (sidechaincompress). Hasil disimpan sebagai aset `video` proyek episode.
- **Unggah:** akun YouTube tersambung milik bisnis; judul `Episode N: judul`; deskripsi = pelajaran, daftar rujukan
  (label R1..), catatan "naskah ditinjau ustadz, gambar dan suara dibuat dengan AI"; kategori Pendidikan (27),
  bahasa `id`, dibuat untuk anak, konten sintetis; dimasukkan ke playlist "Film Sirah" (gagal playlist tidak menggagalkan).
- **Karyawan:** kejadian kantor `agent.task.started/completed/failed` untuk `voiceover_producer`, `video_editor`,
  `youtube_manager` bila agen itu ada.
- **Kabar:** Telegram + halaman Film Sirah (status video, tautan YouTube, tombol "Rakit & unggah lagi" bila gagal).
- **Gagal:** status `failed` dengan pesan; tugas mencoba ulang otomatis 2× (jeda 10 menit) untuk galat jaringan/kuota.

## Untuk pembangun

Nama berkas, detail perintah FFmpeg, dan bentuk endpoint diserahkan ke pembangun, mengikuti pola layanan film yang ada.
