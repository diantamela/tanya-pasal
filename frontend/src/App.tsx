import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Anchor,
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  FileText,
  PanelLeft,
  Receipt,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import { fetchDocuments, streamChat } from './api/client';
import { CorpusModal } from './components/CorpusModal';
import { MessageBubble } from './components/MessageBubble';
import { PdfDrawer } from './components/PdfDrawer';
import { Sidebar } from './components/Sidebar';
import type {
  ChatMessage,
  ChatSession,
  ChatTurn,
  CitationCard,
  CorpusDocument,
  PdfTarget,
} from './types';

const STORAGE_KEY = 'tanyapasal.sessions.v1';

const SAMPLE_PROMPTS = [
  {
    question: 'Apa saja syarat dan batas waktu perpanjangan izin TUKS?',
    label: 'Perizinan TUKS',
    icon: 'anchor' as const,
  },
  {
    question: 'Berapa besaran tarif PNBP jasa labuh untuk kapal niaga dalam negeri?',
    label: 'Tarif PNBP',
    icon: 'receipt' as const,
  },
  {
    question: 'Apakah izin mendirikan bangunan rumah tinggal diatur di sini?',
    label: 'Uji Anti-Halusinasi',
    icon: 'alert' as const,
  },
];

function createEmptySession(): ChatSession {
  return {
    id: `session-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    title: 'Percakapan Baru',
    updatedAt: 'Baru saja',
    messages: [],
  };
}

function loadInitialSessions(): ChatSession[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as ChatSession[];
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed.map((s) => ({
          ...s,
          messages: s.messages.map((m) => ({ ...m, isStreaming: false })),
        }));
      }
    }
  } catch {
    // Abaikan localStorage corrupt
  }
  return [createEmptySession()];
}

export function App() {
  const [sessions, setSessions] = useState<ChatSession[]>(loadInitialSessions);
  const [activeSessionId, setActiveSessionId] = useState<string>(() => sessions[0].id);
  const [documents, setDocuments] = useState<CorpusDocument[]>([]);
  const [selectedDocFilter, setSelectedDocFilter] = useState<string>('all');
  const [inputValue, setInputValue] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [corpusModalOpen, setCorpusModalOpen] = useState(false);

  const [pdfOpen, setPdfOpen] = useState(false);
  const [pdfTarget, setPdfTarget] = useState<PdfTarget | null>(null);

  const scrollEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(sessions));
    } catch {
      // Abaikan kuota storage penuh
    }
  }, [sessions]);

  useEffect(() => {
    fetchDocuments()
      .then((docs) => setDocuments(docs))
      .catch(() => {
        // UI tetap bisa tampil meskipun backend belum hidup
      });
  }, []);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? sessions[0],
    [sessions, activeSessionId],
  );

  const totalChunks = useMemo(
    () => documents.reduce((sum, d) => sum + (d.chunks_count || 0), 0),
    [documents],
  );

  const lastUpdatedLabel = useMemo(() => {
    const dates = documents
      .map((d) => d.updated_at)
      .filter((v): v is string => Boolean(v))
      .sort()
      .reverse();
    if (dates.length === 0) return 'Korpus MVP';
    return new Date(dates[0]).toLocaleDateString('id-ID', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    });
  }, [documents]);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [activeSession.messages.length, isStreaming]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        handleNewSession();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleNewSession = () => {
    const fresh = createEmptySession();
    setSessions((prev) => [fresh, ...prev]);
    setActiveSessionId(fresh.id);
    setMobileSidebarOpen(false);
  };

  const handleDeleteSession = (id: string) => {
    setSessions((prev) => {
      const next = prev.filter((s) => s.id !== id);
      if (next.length === 0) {
        const fresh = createEmptySession();
        setActiveSessionId(fresh.id);
        return [fresh];
      }
      if (id === activeSessionId) {
        setActiveSessionId(next[0].id);
      }
      return next;
    });
  };

  const handleOpenCitation = (cite: CitationCard) => {
    const matchedDoc = documents.find((d) => d.id === cite.document_id);
    setPdfTarget({
      docId: cite.document_id,
      docCode: cite.doc_code,
      docTitle: matchedDoc?.judul ?? cite.doc_code,
      pasalLabel: cite.pasal,
      pageNumber: cite.page_number,
      snippet: cite.snippet,
    });
    setPdfOpen(true);
  };

  const handleToggleTopPdf = () => {
    if (pdfOpen) {
      setPdfOpen(false);
      return;
    }
    if (pdfTarget) {
      setPdfOpen(true);
      return;
    }
    const firstDoc = documents[0];
    setPdfTarget({
      docId: firstDoc?.id ?? 'PP-31-2021',
      docCode: firstDoc?.code ?? 'PP No. 31 Tahun 2021',
      docTitle: firstDoc?.judul ?? 'Penyelenggaraan Bidang Pelayaran',
      pasalLabel: 'Pratinjau Dokumen',
      pageNumber: 1,
    });
    setPdfOpen(true);
  };

  const submitQuestion = async (rawQuestion: string) => {
    const question = rawQuestion.trim();
    if (!question || isStreaming) return;

    const targetSessionId = activeSession.id;
    const history: ChatTurn[] = activeSession.messages
      .filter((m) => !m.isStreaming && m.content.trim().length > 0)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: question,
    };
    const assistantMsgId = `a-${Date.now() + 1}`;
    const assistantPlaceholder: ChatMessage = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      isStreaming: true,
    };

    setInputValue('');
    setIsStreaming(true);

    setSessions((prev) =>
      prev.map((s) => {
        if (s.id !== targetSessionId) return s;
        const isFirst = s.messages.length === 0;
        return {
          ...s,
          title: isFirst ? question.slice(0, 48) : s.title,
          updatedAt: 'Baru saja',
          messages: [...s.messages, userMsg, assistantPlaceholder],
        };
      }),
    );

    const updateAssistant = (updater: (msg: ChatMessage) => ChatMessage) => {
      setSessions((prev) =>
        prev.map((s) =>
          s.id !== targetSessionId
            ? s
            : {
                ...s,
                messages: s.messages.map((m) => (m.id === assistantMsgId ? updater(m) : m)),
              },
        ),
      );
    };

    try {
      await streamChat(
        {
          question,
          history,
          filterDocumentIds: selectedDocFilter === 'all' ? null : [selectedDocFilter],
        },
        {
          onToken: (token) => {
            updateAssistant((m) => ({
              ...m,
              content: m.content + token,
            }));
          },
          onDone: (res) => {
            updateAssistant((m) => ({
              ...m,
              content: res.answer,
              found: res.found,
              citations: res.citations,
              reasoningSteps: res.reasoning_steps,
              suggestedKeywords: res.suggested_keywords,
              providerUsed: res.provider_used,
              disclaimer: res.disclaimer,
              isStreaming: false,
            }));
          },
          onError: (errMsg) => {
            updateAssistant((m) => ({
              ...m,
              found: false,
              content: errMsg,
              isStreaming: false,
            }));
          },
        },
      );
    } catch {
      updateAssistant((m) => ({
        ...m,
        found: false,
        content: 'Tidak dapat terhubung ke server TanyaPasal. Pastikan backend FastAPI berjalan.',
        isStreaming: false,
      }));
    } finally {
      setIsStreaming(false);
    }
  };

  return (
    <div className="bg-white text-slate-800 font-sans h-screen flex overflow-hidden">
      <Sidebar
        sessions={sessions}
        activeSessionId={activeSession.id}
        collapsed={sidebarCollapsed}
        mobileOpen={mobileSidebarOpen}
        documentsCount={documents.length || 18}
        totalChunks={totalChunks}
        lastUpdatedLabel={lastUpdatedLabel}
        onSelectSession={(id) => {
          setActiveSessionId(id);
          setMobileSidebarOpen(false);
        }}
        onNewSession={handleNewSession}
        onDeleteSession={handleDeleteSession}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onOpenCorpusModal={() => setCorpusModalOpen(true)}
      />

      <div className="flex-1 flex flex-col min-w-0 bg-white relative">
        <header className="h-14 px-3 sm:px-5 flex items-center justify-between gap-2 shrink-0 bg-white/80 backdrop-blur-md z-20">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                if (window.innerWidth >= 1024) {
                  setSidebarCollapsed((v) => !v);
                } else {
                  setMobileSidebarOpen(true);
                }
              }}
              title="Buka sidebar riwayat"
              className={`p-2 rounded-xl text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition cursor-pointer ${
                sidebarCollapsed ? 'inline-flex' : 'lg:hidden'
              }`}
            >
              <PanelLeft className="w-4 h-4" />
            </button>

            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl">
              <span className="font-semibold text-sm text-slate-800">TanyaPasal</span>
              <span className="text-xs text-slate-400">·</span>
              <span className="text-xs font-medium text-slate-500">Kepelabuhanan &amp; PNBP</span>
              <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10.5px] font-medium">
                <ShieldCheck className="w-3 h-3" />
                Kutipan Terverifikasi
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={handleToggleTopPdf}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium border border-slate-200 bg-white text-slate-600 hover:text-slate-900 hover:bg-slate-50 transition cursor-pointer"
          >
            <FileText className="w-3.5 h-3.5 text-sky-600" />
            <span>{pdfOpen ? 'Tutup Dokumen PDF' : 'Buka Dokumen PDF'}</span>
          </button>
        </header>

        <main className="flex-1 overflow-y-auto px-4 sm:px-6 pb-4">
          <div className="max-w-[760px] mx-auto w-full">
            {activeSession.messages.length === 0 ? (
              <div className="min-h-[calc(100vh-15rem)] flex flex-col justify-center py-8 sm:py-12 space-y-8">
                <div className="space-y-3">
                  <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-slate-100 text-slate-600 text-xs font-medium">
                    <Sparkles className="w-3.5 h-3.5 text-sky-600" />
                    <span>Asisten Regulasi Berbasis Pasal Resmi</span>
                  </div>
                  <h1 className="text-2xl sm:text-4xl font-bold tracking-tight text-slate-900 leading-tight">
                    Ada aturan kepelabuhanan atau tarif PNBP yang ingin Anda cek?
                  </h1>
                  <p className="text-sm sm:text-base text-slate-500 max-w-2xl leading-relaxed">
                    Tanyakan dalam bahasa sehari-hari. Setiap jawaban disertai kutipan pasal dan
                    halaman PDF asli—jika dasar hukumnya tidak ada di korpus, saya akan menjawab{' '}
                    <span className="text-slate-700 font-medium">&ldquo;tidak ditemukan&rdquo;</span>.
                  </p>
                </div>

                <div className="space-y-2.5">
                  <div className="text-xs font-medium text-slate-400">Coba tanyakan sesuatu:</div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    {SAMPLE_PROMPTS.map((item) => (
                      <button
                        key={item.question}
                        type="button"
                        onClick={() => submitQuestion(item.question)}
                        className="text-left p-4 rounded-2xl bg-[#F9FAFB] hover:bg-slate-100/90 border border-slate-200/80 hover:border-slate-300 transition-all flex flex-col justify-between gap-4 cursor-pointer group"
                      >
                        <p className="text-[13.5px] font-medium text-slate-800 leading-snug group-hover:text-slate-950">
                          {item.question}
                        </p>
                        <div className="flex items-center justify-between text-[11px] text-slate-400">
                          <span className="inline-flex items-center gap-1">
                            {item.icon === 'anchor' && <Anchor className="w-3.5 h-3.5 text-sky-600" />}
                            {item.icon === 'receipt' && (
                              <Receipt className="w-3.5 h-3.5 text-sky-600" />
                            )}
                            {item.icon === 'alert' && (
                              <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />
                            )}
                            {item.label}
                          </span>
                          <ArrowUpRight className="w-3.5 h-3.5 opacity-0 group-hover:opacity-100 text-slate-600 transition" />
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-8 pt-2 pb-6">
                {activeSession.messages.map((msg) => (
                  <MessageBubble
                    key={msg.id}
                    message={msg}
                    onOpenCitation={handleOpenCitation}
                    onSelectKeyword={(kw) => submitQuestion(kw)}
                  />
                ))}
                <div ref={scrollEndRef} />
              </div>
            )}
          </div>
        </main>

        <div className="px-4 sm:px-6 pb-4 pt-2 bg-gradient-to-t from-white via-white to-white/80 shrink-0 z-20">
          <div className="max-w-[760px] mx-auto w-full space-y-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                submitQuestion(inputValue);
              }}
              className="bg-[#F9FAFB] focus-within:bg-white border border-slate-200/90 focus-within:border-slate-300 rounded-3xl p-3 shadow-sm transition-all"
            >
              <textarea
                rows={1}
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    submitQuestion(inputValue);
                  }
                }}
                placeholder="Tanyakan pasal, syarat perizinan, atau tarif PNBP..."
                className="w-full max-h-36 resize-none bg-transparent text-[14.5px] text-slate-800 placeholder:text-slate-400 px-2 pt-0.5 pb-2 focus:outline-none leading-relaxed"
              />

              <div className="flex items-center justify-between gap-2 pt-1.5 border-t border-slate-200/60">
                <div className="relative inline-flex items-center min-w-0 max-w-[260px] sm:max-w-xs">
                  <SlidersHorizontal className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 pointer-events-none" />
                  <select
                    aria-label="Filter peraturan"
                    value={selectedDocFilter}
                    onChange={(e) => setSelectedDocFilter(e.target.value)}
                    className="w-full appearance-none bg-white hover:bg-slate-100/80 border border-slate-200/80 text-slate-600 text-xs font-medium rounded-full pl-8 pr-7 py-1.5 focus:outline-none focus:border-sky-500 transition cursor-pointer truncate"
                  >
                    <option value="all">Semua Peraturan ({documents.length || 18})</option>
                    {documents.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.code} — {doc.topik}
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="w-3.5 h-3.5 text-slate-400 absolute right-2.5 pointer-events-none" />
                </div>

                <button
                  type="submit"
                  disabled={isStreaming || inputValue.trim().length < 2}
                  aria-label="Kirim pertanyaan"
                  className="w-8 h-8 rounded-full bg-slate-900 hover:bg-slate-800 disabled:bg-slate-300 disabled:cursor-not-allowed text-white flex items-center justify-center transition shrink-0 cursor-pointer"
                >
                  <ArrowUp className="w-4 h-4" />
                </button>
              </div>
            </form>

            <p className="text-center text-[11px] text-slate-400 leading-normal px-2">
              Jangan masukkan NIK atau data pribadi pemohon · Ringkasan informatif, bukan nasihat
              hukum.
            </p>
          </div>
        </div>
      </div>

      <PdfDrawer open={pdfOpen} target={pdfTarget} onClose={() => setPdfOpen(false)} />

      <CorpusModal
        open={corpusModalOpen}
        documents={documents}
        totalChunks={totalChunks}
        lastUpdatedLabel={lastUpdatedLabel}
        onClose={() => setCorpusModalOpen(false)}
      />
    </div>
  );
}
