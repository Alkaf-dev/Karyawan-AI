# Film Animasi Sirah Nabawiyyah lewat Google Flow — Rancangan

Tanggal: 2026-12-10 · Status: draf, menunggu persetujuan pemilik

## 1. Maksud dan alasannya

Pemilik ingin channel YouTube berisi **film animasi Sirah Nabawiyyah untuk anak-anak**, bukan lagi
video dokumenter bernarasi dengan gambar diam. Menurut pemilik, anak-anak sekarang lebih tertarik
pada animasi bergerak seperti film. Klip dibuat di **Google Flow (Veo 3.1)** karena hasilnya lebih
bagus daripada Wan di laptop. Pemilik sudah mencoba tiga klip Flow (Sriwijaya, 8 detik, 720p, bersuara),
tapi gayanya tidak seragam dan prompt-nya kurang rinci.

Prinsipnya **gratis**. Karyawan AI mengerjakan semuanya, **kecuali** satu langkah yang tidak bisa
diotomatiskan secara gratis dan sah: membuat klip di Flow. Langkah itu dikerjakan pemilik setiap hari
(salin prompt dan gambar ke Flow, lalu unggah klipnya ke aplikasi). Aplikasi mengingatkan lewat Telegram.

## 2. Tujuan, bukan-tujuan, anti-tujuan

**Tujuan**
- Satu episode ±5 menit = ±38 adegan × 8 detik. Setiap adegan punya waktu, gerakan detik per detik,
  dialog, narasi, dan suara.
- Prompt Flow yang **sangat lengkap**, supaya sebagian besar klip jadi di percobaan pertama
  (kredit Flow gratis terbatas: 50 kredit/hari ≈ 5 klip Veo 3.1 Lite).
- Tokoh terlihat sama dari adegan ke adegan (lembar tokoh + deskripsi tokoh yang disalin persis).
- Setelah semua klip masuk, film disusun, diberi narator, diunggah ke YouTube sebagai
  "dibuat untuk anak-anak", lalu dipotong jadi Shorts. Semua tanpa campur tangan pemilik.

**Bukan tujuan (sekarang)**
- Membuat klip otomatis lewat Veo API (berbayar ±$15–20/episode). Bentuk naskah dan prompt harus
  tetap cocok kalau nanti pindah ke sana, tapi pemanggilan API tidak dibangun sekarang.
- Robot browser yang mengoperasikan Flow. **Dilarang**: melanggar aturan Google, akun bisa diblokir.
- Wan 2.2 untuk film ini (kualitasnya ditolak pemilik).
- WhatsApp (pemilik memilih Telegram karena gratis).

**Anti-tujuan (gagal walaupun secara teknis berjalan)**
- Rasulullah ﷺ tampil dalam bentuk apa pun (wajah, tubuh, siluet, bayangan, tangan) atau disuarakan.
- Kisah yang dikarang: dialog, nama, atau kejadian tanpa dasar riwayat.
- Episode tayang tanpa naskahnya disetujui manusia (ustadz).
- Ada model berbayar yang diam-diam dipakai sebagai cadangan.

## 3. Aturan isi (tetap, ditanam di setiap prompt naskah dan prompt Flow)

| Siapa / apa | Aturan |
|---|---|
| Rasulullah ﷺ | Tidak ditampilkan dan tidak disuarakan. Sabda beliau dibacakan narator ("Rasulullah ﷺ bersabda…"). Kehadiran beliau hanya lewat reaksi orang lain atau arah kamera. |
| Istri-istri Nabi dan Ahlul Bait | Tidak ditampilkan, hanya diceritakan narator. |
| Para sahabat | Boleh tampil **tanpa wajah**: dari belakang, wajah dalam bayangan pekat, atau di luar bingkai. |
| Tokoh pemandu | Satu anak fiksi yang sama di semua episode (contoh nama kerja: "Umar", usia ±10). Dia yang paling banyak bicara di layar. Jelas fiksi: tidak pernah berbicara atas nama sahabat atau Nabi ﷺ. **Juga tanpa wajah.** Dikenali dari baju, postur, rambut, dan suaranya. |
| Semua tokoh | **Tidak ada wajah sama sekali**, termasuk tokoh fiksi dan orang biasa. Gaya "faceless" seperti klip uji "Faceless merchants": wajah polos tanpa mata, hidung, mulut, atau tertutup bayangan. Dialog tetap ada (suara dari Flow), tanpa gerak bibir. |
| Perang | Hanya POV orang pertama: tangan memegang pedang/perisai, debu, panji, suara. Tanpa darah, tanpa wajah musuh, tanpa korban. |
| Bahasa | Sederhana untuk anak. Setiap episode punya satu pelajaran yang disebut di akhir. |
| Sumber | Setiap episode merujuk kitab sirah, default *Ar-Rahiq Al-Makhtum*. Naskah mencatat rujukan per bagian. Kalimat yang tidak berdasar riwayat ditandai `[PERLU RUJUKAN]`, dan naskah bertanda ini tidak bisa disetujui. |
| Layar | Tanpa teks atau subtitle di dalam klip Flow. |
| Musik | **Tanpa musik sama sekali.** Tidak di Flow, tidak saat penyusunan. Yang ada hanya dialog, narator, dan suara suasana. |

## 4. Pendekatan yang dipertimbangkan

1. **Bertahap: paket Flow dulu, penyusunan menyusul (dipilih).** Tahap 1: naskah → persetujuan → gambar →
   halaman Paket Flow + Telegram. Tahap 2: unggah klip → penyusunan → YouTube → Shorts. Kelebihannya,
   pemilik sudah bisa mulai memakai Flow setelah tahap 1, dan format prompt bisa diperbaiki dari pengalaman
   nyata sebelum tahap 2 dibangun.
2. **Lengkap sekaligus.** Isinya sama, tapi baru bisa dipakai di akhir. Risikonya, bagian penyusunan
   harus dibongkar kalau format prompt berubah setelah dicoba di Flow.
3. **Hanya paket Flow; pemilik menyusun sendiri di Flow/CapCut.** Paling murah dibangun, tapi bertentangan
   dengan keinginan "karyawan AI yang mengerjakan semuanya".

Klip juga dipertimbangkan dibuat lewat Veo API (berbayar, otomatis penuh) dan Wan di laptop (gratis,
kualitas ditolak). Pemilik memilih Flow gratis dan langkah manual harian.

## 5. Alur

```
[Seri "Film Sirah"]  lembar tokoh tetap (character bible) + gaya tetap
      │
[Episode]  topik (mis. "Hijrah ke Madinah"), target 5 menit
      │ 1. Gemini gratis menulis naskah per-adegan (±38 × 8 detik)
      │ 2. Pemilik menekan "setuju" setelah mengecek ke ustadz di luar aplikasi
      │    (tolak + catatan → hanya adegan yang ditandai ditulis ulang)
      │ 3. Laptop menggambar: lembar tokoh (sekali per seri) + gambar awal tiap adegan
      │ 4. Halaman Paket Flow terbuka; Telegram jam 07.00 WIB: "jatah hari ini adegan 11–15"
      │ 5. Pemilik: unduh gambar + salin prompt → Flow → unggah klip ke adegannya
      │    (pengingat kedua jam 16.00 WIB kalau jatah hari itu belum masuk)
      │ 6. Semua adegan punya klip → penyusunan otomatis
      │ 7. Status "menunggu ditonton": pemilik menonton film utuh → setujui, atau
      │    "ganti klip adegan X" (adegan itu kembali ke Paket Flow, lalu susun ulang)
      │ 8. Unggah ke channel YouTube BARU (madeForKids = true) → potong Shorts
```

### 5.1 Seri dan lembar tokoh
- Satu seri menyimpan: gaya visual (contoh: *"3D animated feature film, soft warm lighting, rich textures"*),
  daftar tokoh tetap beserta **deskripsi tetap** (bahasa Inggris, disalin kata per kata ke setiap prompt),
  dan aturan isi di atas.
- Tokoh sahabat yang muncul di episode baru ditambahkan ke seri dengan deskripsi tetapnya, dan selalu
  ditandai *face hidden*.
- Setiap tokoh yang tampil punya **lembar tokoh** (gambar dari laptop) untuk dimasukkan ke Flow sebagai
  *ingredient*.

### 5.2 Naskah per-adegan (Gemini gratis)
- Memakai jalur model gratis yang sudah ada (`_visual_planners`, mode `strict`): model utama, lalu
  cadangan gratis di provider yang sama. **Tidak ada** pindah diam-diam ke model berbayar. Kalau semua
  sibuk atau kuota habis, tampilkan pesan "coba lagi setelah …".
- Naskah episode yang panjang boleh ditulis dalam beberapa panggilan (misalnya kerangka dulu, lalu
  adegan per bagian) supaya muat di batas keluaran model gratis.
- Isi tiap adegan:
  - nomor, waktu (`1:20–1:28`), lokasi dan waktu hari
  - tokoh yang tampil (dari seri), semuanya *faceless*
  - gambar awal: satu kalimat untuk gambar laptop
  - kamera: jenis shot, lensa, gerakan
  - gerakan per detik (0–2, 2–5, 5–8)
  - dialog tokoh: siapa, nada, kalimat bahasa Indonesia, maksimal ±15 kata
  - narasi: bahasa Indonesia, harus muat 8 detik (≤ ±18 kata), boleh kosong
  - suara suasana
  - rujukan kitab
- Validasi sebelum disimpan: jumlah dan durasi adegan benar; tidak ada adegan yang menampilkan atau
  menyuarakan Nabi ﷺ, istri, atau Ahlul Bait; sahabat selalu *face hidden*; dialog dan narasi tidak
  melebihi batas kata. Kalau tidak lolos, minta model memperbaiki (maksimal 2 kali), setelah itu gagal
  dengan pesan jelas.

### 5.3 Prompt Flow
Dirakit **oleh kode** dari data adegan + seri (bukan teks bebas dari model), supaya bagian tetap selalu ada:

```
STYLE: <gaya seri>, 16:9, 24fps.
CHARACTERS (identical every scene): <deskripsi tetap tiap tokoh yang tampil>
SETTING: ...
CAMERA: ...
ACTION (0–8s): 0–2s ... / 2–5s ... / 5–8s ...
DIALOGUE: <tokoh> (<nada>, Indonesian): "..."
AUDIO: <suara suasana>. No music.
RULES: no text or subtitles on screen; no music; the Prophet ﷺ never appears; ALL characters are
faceless (blank smooth faces, no eyes/nose/mouth, or face in shadow); no lip movement; no blood;
gentle, child-friendly.
```

Narasi **tidak** masuk prompt Flow, karena ditambahkan saat penyusunan. Dialog tetap bahasa Indonesia.

**Mode Flow:** *Frames to Video* dengan gambar awal dari laptop sebagai frame pertama (mode utama).
Lembar tokoh tetap disediakan untuk diunduh, kalau pemilik ingin memakai *Ingredients to Video*
untuk adegan tertentu. Halaman Paket Flow menulis mode yang disarankan per adegan.

### 5.4 Gambar di laptop
- Agen render yang sudah ada (`tools/render-agent/render_agent.py` + `LocalRenderService`) mendapat
  **gaya gambar baru: animasi 3D**. Checkpoint SDXL bergaya animasi 3D dipilih builder, dengan lisensi yang
  mengizinkan pemakaian komersial (channel dimonetisasi). Model anime yang lama tetap ada untuk video
  cerita lama.
- Pekerjaan: lembar tokoh (sekali per seri/tokoh) dan gambar awal per adegan, ukuran 16:9.
- Wajah sahabat cenderung tetap tergambar oleh model. Karena itu pemilik bisa menekan **"gambar ulang"**
  per gambar, dan prompt gambar selalu meminta sudut belakang atau bayangan.

### 5.5 Halaman Paket Flow (aplikasi)
- Daftar adegan per episode: gambar awal (unduh), lembar tokoh yang dipakai (unduh), prompt Flow
  (tombol salin), status klip, tombol unggah klip.
- Bagian "jatah hari ini" (default 5 adegan, bisa diatur) dan progres `10/38`.
- Unggahan klip: MP4, durasi ±8 detik, ukuran wajar. Mengunggah ulang menggantikan klip lama (retake).
- Halaman hanya terbuka untuk episode yang naskahnya sudah disetujui.
- **Mengubah adegan setelah disetujui:** kamera, gaya, dan gambar boleh diubah bebas (termasuk
  menyunting prompt Flow untuk retake). Mengubah dialog, narasi, atau isi kejadian membuat **adegan itu
  saja** kembali ke status "perlu disetujui", dan prompt-nya disembunyikan sampai disetujui lagi. Bagian
  tetap (STYLE/CHARACTERS/RULES) tidak bisa disunting per adegan.

### 5.5a Persetujuan naskah
- Tidak ada akun ustadz. **Pemilik** membaca naskah di aplikasi, mengecek ke ustadz di luar aplikasi, lalu
  menekan *setuju* atau *tolak* per episode, dengan catatan per adegan. Persetujuan mencatat siapa dan kapan.
- Tolak + catatan: hanya adegan yang ditandai yang ditulis ulang oleh Gemini, lalu kembali ke pemilik.
- Naskah bertanda `[PERLU RUJUKAN]` tidak bisa disetujui.

### 5.6 Pengingat Telegram
- Bot Telegram milik pemilik (token di `.env`). Chat pemilik dihubungkan sekali lewat `/start <kode>`
  dari halaman pengaturan.
- **07.00 WIB (00.00 UTC):** "Film Sirah · Ep 1 — jatah hari ini adegan 11–15 · progres 10/38" + tautan
  ke halaman Paket Flow.
- **16.00 WIB (09.00 UTC):** pengingat kedua, hanya kalau jatah hari itu belum semua diunggah.
- Tidak mengirim apa pun kalau tidak ada episode yang menunggu klip.
- Notifikasi di aplikasi tetap dibuat sebagai cadangan.
- Kerja tetap di aplikasi. Bot tidak menerima unggahan klip (bisa ditambah nanti).

### 5.7 Penyusunan (tahap 2)
- Klip disambung sesuai urutan. Suara asli Flow (dialog + suasana) dipertahankan.
- Narator: **Gemini TTS gratis**, satu suara tetap untuk seluruh seri, per adegan. Diletakkan di awal
  adegannya, dan suara Flow diturunkan (*ducking*) saat narator bicara. Kalau kuota gratis habis, tunggu
  dan coba lagi; tidak pindah ke OpenAI TTS berbayar.
- **Tanpa musik latar.** Hanya suara Flow dan narator.
- Kartu judul pembuka/penutup boleh berupa teks yang dibuat ffmpeg (bukan dari Flow).
- **Ditonton dulu sebelum tayang:** hasil susunan berstatus "menunggu ditonton". Pemilik menonton di
  aplikasi, lalu (a) *setujui* → lanjut unggah, atau (b) *ganti klip adegan X, Y* → adegan itu kembali ke
  Paket Flow (ikut jatah harian dan pengingat Telegram) → setelah klip baru masuk, film disusun ulang dan
  ditonton lagi. Telegram memberi tahu saat film siap ditonton. Tidak ada unggahan ke YouTube sebelum
  disetujui.
- Unggah ke **channel YouTube baru** khusus film ini (bukan channel dokumenter yang ada), dengan
  `selfDeclaredMadeForKids: true`, judul, deskripsi (mencantumkan rujukan kitab dan keterangan
  "animasi buatan AI"), lalu pemotong Shorts. Channel baru perlu dihubungkan (OAuth) di aplikasi. Builder
  memastikan apakah aplikasi bisa memegang lebih dari satu channel per bisnis atau perlu bisnis baru. Status
  audit YouTube untuk proyek API yang sama tetap berlaku; unggahan tetap Private sampai audit disetujui.
  Setelah itu, video dijadikan Public hanya oleh pemilik (tidak otomatis).

## 6. Yang sudah diputuskan pemilik
- Film animasi untuk anak, tentang Sirah Nabawiyyah.
- Aturan tampilan tokoh C + perang POV (bagian 3).
- Campuran: tokoh bicara di Flow, narator sebagai pelengkap.
- Gambar acuan dibuat di laptop (gratis).
- Semua klip di Flow gratis, tidak ada Wan.
- Episode ±5 menit.
- Karyawan AI mengerjakan semuanya kecuali membuat klip di Flow.
- Gambar dan prompt disiapkan di aplikasi; pemilik menyalin ke Flow.
- Prompt Flow harus sangat lengkap.
- Pengingat lewat Telegram.
- Dibangun bertahap (pendekatan 1).
- Film ditonton dulu oleh pemilik sebelum diunggah.
- Persetujuan naskah oleh pemilik setelah mengecek ke ustadz di luar aplikasi (tanpa akun ustadz).
- Channel YouTube baru.
- Tanpa musik sama sekali; semua tokoh tanpa wajah.

## 7. Keputusan saya (Claude) yang bisa dikoreksi
- Prompt Flow berbahasa Inggris, dialog dan narasi bahasa Indonesia.
- Jatah harian default 5 adegan; jam pengingat 07.00 dan 16.00 WIB.
- Rujukan default *Ar-Rahiq Al-Makhtum*.
- Narator memakai Gemini TTS gratis.
- Mode Flow utama: *Frames to Video* dengan gambar awal dari laptop; lembar tokoh sebagai opsi.
- Setelah disetujui: kamera/gambar bebas diubah; dialog/narasi/isi kejadian perlu disetujui ulang per adegan.
- Video jadi Public hanya lewat tangan pemilik.

## 8. Diserahkan ke builder
- Bentuk tabel dan model data (seri, tokoh, episode, adegan, klip), nama endpoint, tata letak halaman.
- Checkpoint animasi 3D yang dipakai di laptop (lisensi komersial wajib).
- Cara memecah panggilan Gemini untuk naskah panjang.
- Detail mixing audio (level ducking, fade).
- Urutan pengerjaan di dalam tiap tahap.
