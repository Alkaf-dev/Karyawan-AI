import Link from "next/link";

/** Public footer: policy links plus the YouTube API Services disclosure reviewers look for. */
export function LegalFooter() {
  return (
    <div className="mt-8 space-y-2 border-t border-white/10 pt-5 text-center text-[11px] leading-relaxed text-slate-500">
      <p>
        Karyawan AI menggunakan <span className="font-medium text-slate-300">YouTube API Services</span> untuk
        mengunggah video dan menampilkan statistik channel milik Anda. Dengan menyambungkan YouTube, Anda setuju
        dengan{" "}
        <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer" className="underline hover:text-slate-300">
          Persyaratan Layanan YouTube
        </a>{" "}
        dan{" "}
        <a href="https://policies.google.com/privacy" target="_blank" rel="noreferrer" className="underline hover:text-slate-300">
          Kebijakan Privasi Google
        </a>
        .
      </p>
      <p className="space-x-3">
        <Link href="/privacy" className="text-teal-300 hover:text-teal-200">
          Kebijakan Privasi
        </Link>
        <span aria-hidden>·</span>
        <Link href="/terms" className="text-teal-300 hover:text-teal-200">
          Ketentuan Layanan
        </Link>
      </p>
    </div>
  );
}
