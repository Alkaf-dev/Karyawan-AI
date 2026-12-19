# Film Sirah: pemeriksaan & persetujuan naskah otomatis

Disetujui pemilik 2026-12-19 ("gas, kerjakan").

## Maksud
Pemilik tidak lagi harus menyetujui setiap naskah. Karyawan pemeriksa (Fact Checker) memeriksa naskah, meminta
penulis memperbaiki, memeriksa ulang (maks 3 putaran); naskah yang lolos disetujui otomatis dan alur berlanjut.

## Aturan
- Pemeriksaan = cek kode (narasi berulang antaradegan, [PERLU RUJUKAN]) + model gratis yang membaca seluruh naskah
  bersama teks rujukan: adegan berulang, kalimat pengisi, ucapan tanpa pembicara jelas, klaim di luar rujukan,
  masalah akidah, bahasa tidak ramah anak. Balasan: daftar {adegan, catatan}.
- Ada masalah → `reject_episode` dengan catatan (maks 10 adegan per putaran) → periksa lagi. Maks `film_review_rounds` = 3.
- Lolos → `approve_episode` tanpa pengguna (disetujui oleh sistem, audit `film.episode_auto_approved`), kabar Telegram
  "lolos pemeriksaan otomatis" + pelajaran + daftar rujukan, agar ustadz bisa memeriksa belakangan.
- Tidak lolos setelah 3 putaran / tulis ulang gagal → tetap `needs_approval`, kabar ke pemilik dengan catatan sisa.
- Sakelar per seri `auto_approve` (default menyala), di halaman Film Sirah.
- Stok: naskah berikutnya hanya ditulis bila episode `approved` (belum lengkap klipnya) < `film_stock_ahead` = 2;
  saat sebuah episode menjadi `clips_complete`, penulisan berikutnya dilanjutkan.
- Kejadian kantor untuk peran `fact_checker`.

## Pendekatan
Dipilih: layanan `film_review.py` yang dipanggil tepat setelah naskah selesai ditulis (tugas worker / inline).
Ditolak: agen umum task executor (terlalu longgar); pemeriksa terjadwal (beat) yang menyapu naskah (lebih lambat, lebih rumit).

## Rencana singkat
1. Kolom `film_series.auto_approve` + migrasi; setting `film_review_rounds`, `film_stock_ahead`; `approve_episode(user=None)`.
2. `film_review.py`: `duplicate_problems(shots)`, `review_prompt(...)`, `parse_review(data, numbers)`, `FilmScriptReviewer.run(episode_id)`.
3. Hook setelah tulis naskah (tugas + inline); stok-di-depan di `_write_next_after`; lanjut saat `clips_complete`.
4. API `auto_approve` di PATCH seri + respons; sakelar di halaman.
Tes: lolos langsung → approved+kabar; masalah lalu lolos → satu tulis ulang; 3 putaran gagal → needs_approval;
sakelar mati → tidak diperiksa; stok penuh → tidak menulis berikutnya; duplikasi narasi terdeteksi.
