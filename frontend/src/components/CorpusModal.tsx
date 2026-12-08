import { BookOpenCheck, X } from 'lucide-react';
import type { CorpusDocument } from '../types';

interface CorpusModalProps {
  open: boolean;
  documents: CorpusDocument[];
  totalChunks: number;
  lastUpdatedLabel: string;
  onClose: () => void;
}

export function CorpusModal({
  open,
  documents,
  totalChunks,
  lastUpdatedLabel,
  onClose,
}: CorpusModalProps) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="corpusModalTitle"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-3xl max-h-[85vh] flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-slate-900 text-white flex items-center justify-center">
              <BookOpenCheck className="w-4 h-4 text-sky-400" />
            </div>
            <div>
              <h2 id="corpusModalTitle" className="text-base font-bold text-slate-900">
                Daftar Peraturan dalam Korpus ({documents.length} Dokumen)
              </h2>
              <p className="text-xs text-slate-500">
                {totalChunks > 0 ? `${totalChunks} potongan pasal terindeks` : 'Katalog korpus JDIH'} ·
                Pembaruan terakhir {lastUpdatedLabel}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Tutup modal korpus"
            className="p-2 rounded-xl text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          <div className="overflow-x-auto border border-slate-200/80 rounded-xl">
            <table className="w-full text-left border-collapse text-xs sm:text-sm">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-3.5">Peraturan</th>
                  <th className="py-3 px-3.5">Topik</th>
                  <th className="py-3 px-3.5 text-center">Tahun</th>
                  <th className="py-3 px-3.5 text-right">Potongan</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {documents.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50/80 transition">
                    <td className="py-2.5 px-3.5">
                      <div className="font-semibold text-slate-900 flex items-center gap-2">
                        <span>{doc.code}</span>
                        {doc.status_peraturan !== 'berlaku' && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-medium">
                            {doc.status_peraturan}
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-500">{doc.judul}</div>
                    </td>
                    <td className="py-2.5 px-3.5">
                      <span className="inline-flex px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[11px] font-medium">
                        {doc.topik}
                      </span>
                    </td>
                    <td className="py-2.5 px-3.5 text-center font-mono text-xs">{doc.tahun}</td>
                    <td className="py-2.5 px-3.5 text-right font-mono text-xs text-slate-600">
                      {doc.chunks_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="px-5 py-3.5 border-t border-slate-100 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>
            Peraturan lama/diubah ditandai <em>&ldquo;Periksa perubahan terbaru&rdquo;</em> pada kartu
            kutipan.
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold transition cursor-pointer"
          >
            Tutup
          </button>
        </div>
      </div>
    </div>
  );
}
