import type { Metadata } from "next";

import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = { title: "Ketentuan Layanan — Karyawan AI" };

export default function TermsPage() {
  return (
    <LegalPage title="Ketentuan Layanan" updated="6 Desember 2026">
      <p>
        Dengan memakai Karyawan AI, Anda menyetujui ketentuan berikut. Jika tidak setuju, mohon tidak menggunakan
        aplikasi ini.
      </p>

      <h2>Layanan</h2>
      <p>
        Karyawan AI membantu membuat konten (naskah, gambar, narasi, video) dengan AI dan menerbitkannya ke akun
        media sosial yang Anda sambungkan. Fitur dapat berubah sewaktu-waktu.
      </p>

      <h2>Tanggung jawab pengguna</h2>
      <ul>
        <li>Anda bertanggung jawab atas konten yang diterbitkan melalui akun Anda.</li>
        <li>
          Anda wajib mematuhi aturan setiap platform, termasuk{" "}
          <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">
            Persyaratan Layanan YouTube
          </a>{" "}
          dan kewajiban menandai konten yang dibuat dengan AI.
        </li>
        <li>Dilarang memakai aplikasi untuk konten yang melanggar hukum, menyesatkan, atau melanggar hak cipta.</li>
      </ul>

      <h2>Layanan API YouTube</h2>
      <p>
        Fitur YouTube di aplikasi ini menggunakan YouTube API Services. Dengan menyambungkan atau memakai fitur
        YouTube, Anda menyatakan setuju untuk terikat pada{" "}
        <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">
          Persyaratan Layanan YouTube
        </a>
        . Penggunaan data Anda oleh Google diatur dalam{" "}
        <a href="https://policies.google.com/privacy" target="_blank" rel="noreferrer">
          Kebijakan Privasi Google
        </a>
        .
      </p>

      <h2>Konten buatan AI</h2>
      <p>
        Konten yang dihasilkan AI dapat mengandung kekeliruan. Periksa kembali fakta penting sebelum menerbitkan.
        Gambar tokoh sejarah bersifat ilustrasi, bukan potret asli.
      </p>

      <h2>Langganan dan pembayaran</h2>
      <p>
        Paket berbayar berlaku sesuai periode yang dibeli. Pembayaran yang sudah dikonfirmasi tidak dapat
        dikembalikan, kecuali diatur lain oleh pengelola.
      </p>

      <h2>Batasan tanggung jawab</h2>
      <p>
        Layanan disediakan apa adanya. Kami tidak menjamin hasil pendapatan tertentu dan tidak bertanggung jawab
        atas kerugian akibat keputusan yang diambil berdasarkan konten buatan AI.
      </p>

      <h2>Privasi</h2>
      <p>
        Penggunaan data Anda dijelaskan dalam <a href="/privacy">Kebijakan Privasi</a>.
      </p>
    </LegalPage>
  );
}
