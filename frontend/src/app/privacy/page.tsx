import type { Metadata } from "next";

import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = { title: "Kebijakan Privasi — Karyawan AI" };

export default function PrivacyPage() {
  return (
    <LegalPage title="Kebijakan Privasi" updated="6 Desember 2026">
      <p>
        Karyawan AI adalah aplikasi yang membantu pemilik usaha membuat dan menerbitkan konten (misalnya video
        YouTube) dengan bantuan AI. Halaman ini menjelaskan data apa yang kami kumpulkan, untuk apa, dan bagaimana
        Anda dapat menghapusnya.
      </p>

      <h2>Data yang kami kumpulkan</h2>
      <ul>
        <li>Data akun: nama, alamat email, dan kata sandi (disimpan dalam bentuk hash).</li>
        <li>Data usaha dan konten yang Anda buat di aplikasi: naskah, gambar, narasi suara, dan video.</li>
        <li>Data pesanan dan pembayaran yang diperlukan untuk memproses transaksi.</li>
        <li>
          Jika Anda menyambungkan akun YouTube: token akses OAuth, informasi channel (nama, ID, statistik), daftar
          video, dan data analitik channel Anda (termasuk perkiraan pendapatan, jika channel sudah dimonetisasi).
        </li>
      </ul>

      <h2>Penggunaan layanan API YouTube</h2>
      <p>
        Aplikasi ini menggunakan <strong>YouTube API Services</strong>. Dengan menyambungkan akun YouTube, Anda juga
        terikat pada{" "}
        <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">
          Persyaratan Layanan YouTube
        </a>{" "}
        dan{" "}
        <a href="https://policies.google.com/privacy" target="_blank" rel="noreferrer">
          Kebijakan Privasi Google
        </a>
        .
      </p>
      <p>Data dari akun YouTube Anda hanya dipakai untuk:</p>
      <ul>
        <li>mengunggah video, judul, deskripsi, dan thumbnail yang Anda buat di aplikasi ke channel Anda;</li>
        <li>menampilkan statistik dan kesiapan monetisasi channel Anda di dasbor aplikasi.</li>
      </ul>
      <p>
        Data Google/YouTube Anda tidak dijual, tidak dibagikan kepada pihak ketiga, dan tidak dipakai untuk iklan.
        Penggunaan dan pemindahan informasi yang diterima dari Google API mengikuti{" "}
        <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noreferrer">
          Google API Services User Data Policy
        </a>
        , termasuk ketentuan Limited Use.
      </p>

      <h2>Penyimpanan di perangkat Anda</h2>
      <p>
        Aplikasi menyimpan token sesi login di penyimpanan browser Anda (local storage) agar Anda tetap masuk.
        Kami tidak memakai cookie iklan atau pelacak pihak ketiga. Data ini terhapus saat Anda keluar (logout) atau
        membersihkan data browser.
      </p>

      <h2>Penyimpanan dan keamanan</h2>
      <p>
        Data disimpan di server kami dan dilindungi dengan koneksi terenkripsi (HTTPS). Token OAuth disimpan dalam
        keadaan terenkripsi dan hanya dipakai oleh sistem untuk tindakan yang Anda minta.
      </p>

      <h2>Mencabut akses dan menghapus data</h2>
      <ul>
        <li>
          Anda dapat memutuskan sambungan YouTube kapan saja dari aplikasi, atau melalui{" "}
          <a href="https://myaccount.google.com/permissions" target="_blank" rel="noreferrer">
            halaman izin akun Google
          </a>
          .
        </li>
        <li>
          Saat sambungan diputus, token akses langsung dihapus. Data YouTube yang tersimpan (statistik channel dan
          video) dihapus otomatis paling lambat 30 hari kemudian, atau lebih cepat atas permintaan Anda. Selama
          tersambung, data tersebut diperbarui setiap hari.
        </li>
        <li>Untuk menghapus akun dan seluruh data, hubungi pengelola aplikasi melalui email dukungan.</li>
      </ul>

      <h2>Perubahan kebijakan</h2>
      <p>Kebijakan ini dapat diperbarui. Tanggal pembaruan terakhir selalu tercantum di bagian atas halaman.</p>
    </LegalPage>
  );
}
