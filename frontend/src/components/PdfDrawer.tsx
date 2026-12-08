import { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Minus,
  Plus,
  X,
} from 'lucide-react';
import { getDocumentPdfUrl } from '../api/client';
import type { PdfTarget } from '../types';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

interface PdfDrawerProps {
  open: boolean;
  target: PdfTarget | null;
  onClose: () => void;
}

export function PdfDrawer({ open, target, onClose }: PdfDrawerProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [loading, setLoading] = useState(false);
  const [fallbackMode, setFallbackMode] = useState(false);

  useEffect(() => {
    if (!open || !target) return;
    setPageNumber(Math.max(1, target.pageNumber));
    setFallbackMode(false);
    setLoading(true);

    let cancelled = false;
    const url = getDocumentPdfUrl(target.docId);
    const loadingTask = pdfjsLib.getDocument(url);

    loadingTask.promise
      .then((loadedPdf) => {
        if (cancelled) {
          loadedPdf.destroy();
          return;
        }
        setPdfDoc(loadedPdf);
        setTotalPages(loadedPdf.numPages);
        setPageNumber(Math.min(Math.max(1, target.pageNumber), loadedPdf.numPages));
        setLoading(false);
      })
      .catch(() => {
        if (cancelled) return;
        setPdfDoc(null);
        setFallbackMode(true);
        setTotalPages(Math.max(target.pageNumber, 1));
        setLoading(false);
      });

    return () => {
      cancelled = true;
      loadingTask.destroy().catch(() => {});
    };
  }, [open, target?.docId, target?.pageNumber]);

  useEffect(() => {
    if (!pdfDoc || !canvasRef.current || fallbackMode) return;
    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;

    pdfDoc.getPage(pageNumber).then((page) => {
      if (cancelled || !canvasRef.current) return;
      const scale = (zoom / 100) * 1.25;
      const viewport = page.getViewport({ scale });
      const canvas = canvasRef.current;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      canvas.height = viewport.height;
      canvas.width = viewport.width;
      renderTask = page.render({ canvasContext: ctx, viewport });
      renderTask.promise.catch(() => {});
    });

    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdfDoc, pageNumber, zoom, fallbackMode]);

  if (!open || !target) return null;

  return (
    <aside className="fixed inset-0 lg:static lg:inset-auto z-40 lg:z-20 w-full lg:w-[46%] xl:w-[44%] bg-[#F3F4F6] border-l border-slate-200 flex flex-col shrink-0">
      <div className="h-14 bg-white border-b border-slate-200 px-4 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={onClose}
            className="lg:hidden inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-medium"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Kembali</span>
          </button>

          <div className="w-7 h-7 rounded-lg bg-sky-50 text-sky-600 hidden lg:flex items-center justify-center shrink-0">
            <FileText className="w-4 h-4" />
          </div>

          <div className="truncate">
            <div className="flex items-center gap-2">
              <span className="text-xs sm:text-sm font-bold text-slate-900 truncate">
                {target.docCode}
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-sky-50 border border-sky-200/80 text-sky-700 font-mono text-[10.5px] font-semibold shrink-0">
                {target.pasalLabel}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 truncate">{target.docTitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <a
            href={getDocumentPdfUrl(target.docId)}
            download={`${target.docId}.pdf`}
            className="p-2 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition"
            title="Unduh PDF asli"
          >
            <Download className="w-4 h-4" />
          </a>
          <button
            type="button"
            onClick={onClose}
            className="hidden lg:inline-flex p-2 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition cursor-pointer"
            title="Tutup panel dokumen"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="bg-[#F9FAFB] border-b border-slate-200/80 px-4 py-2 flex items-center justify-between gap-2 text-xs shrink-0">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={pageNumber <= 1}
            onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            className="p-1.5 rounded-lg bg-white border border-slate-200 hover:bg-slate-100 disabled:opacity-40 text-slate-600 transition cursor-pointer"
            title="Halaman sebelumnya"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span className="px-2.5 py-1 rounded-lg bg-white border border-slate-200 font-mono text-[11px] text-slate-600">
            Hal. <strong className="text-slate-900">{pageNumber}</strong> / {totalPages}
          </span>
          <button
            type="button"
            disabled={pageNumber >= totalPages}
            onClick={() => setPageNumber((p) => Math.min(totalPages, p + 1))}
            className="p-1.5 rounded-lg bg-white border border-slate-200 hover:bg-slate-100 disabled:opacity-40 text-slate-600 transition cursor-pointer"
            title="Halaman berikutnya"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="flex items-center gap-1 bg-white border border-slate-200 rounded-lg p-0.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(60, z - 15))}
            className="p-1 rounded-md hover:bg-slate-100 text-slate-600 transition cursor-pointer"
            title="Perkecil"
          >
            <Minus className="w-3.5 h-3.5" />
          </button>
          <span className="font-mono text-[11px] text-slate-600 w-10 text-center">{zoom}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(180, z + 15))}
            className="p-1 rounded-md hover:bg-slate-100 text-slate-600 transition cursor-pointer"
            title="Perbesar"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 sm:p-6 flex justify-center items-start">
        {loading ? (
          <div className="py-12 text-xs text-slate-500">Memuat dokumen PDF...</div>
        ) : fallbackMode ? (
          <div className="w-full max-w-[560px] bg-white shadow-sm border border-slate-200/90 rounded-sm p-6 sm:p-8 space-y-4">
            <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-md bg-amber-50 border border-amber-200 text-amber-800 text-[11px] font-medium">
              Berkas PDF asli ({target.docId}.pdf) belum tersedia di server. Menampilkan kutipan
              pasal terverifikasi.
            </div>
            <div className="border-l-4 border-sky-600 bg-amber-50/70 p-4 rounded-r-lg space-y-1.5">
              <div className="font-mono text-xs font-bold text-slate-900">
                {target.docCode} · {target.pasalLabel} (Hal. {target.pageNumber})
              </div>
              <p className="text-sm text-slate-800 leading-relaxed">
                {target.snippet ?? 'Silakan unggah PDF asli ke data/pdfs/ untuk pratinjau halaman penuh.'}
              </p>
            </div>
          </div>
        ) : (
          <div className="bg-white shadow-sm border border-slate-200/90 rounded-sm p-2">
            <canvas ref={canvasRef} className="max-w-full h-auto block" />
          </div>
        )}
      </div>
    </aside>
  );
}
