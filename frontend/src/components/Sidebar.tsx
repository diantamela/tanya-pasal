import { BookOpenCheck, ChevronRight, PanelLeftClose, Plus, Sparkles, Trash2, X } from 'lucide-react';
import type { ChatSession } from '../types';

interface SidebarProps {
  sessions: ChatSession[];
  activeSessionId: string;
  collapsed: boolean;
  mobileOpen: boolean;
  documentsCount: number;
  totalChunks: number;
  lastUpdatedLabel: string;
  onSelectSession: (id: string) => void;
  onNewSession: () => void;
  onDeleteSession: (id: string) => void;
  onToggleCollapse: () => void;
  onCloseMobile: () => void;
  onOpenCorpusModal: () => void;
}

export function Sidebar({
  sessions,
  activeSessionId,
  collapsed,
  mobileOpen,
  documentsCount,
  totalChunks,
  lastUpdatedLabel,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onToggleCollapse,
  onCloseMobile,
  onOpenCorpusModal,
}: SidebarProps) {
  return (
    <>
      {mobileOpen && (
        <div
          onClick={onCloseMobile}
          className="fixed inset-0 bg-slate-900/25 backdrop-blur-[1px] z-30 lg:hidden"
        />
      )}

      <aside
        className={`fixed lg:static inset-y-0 left-0 z-40 bg-[#F9FAFB] border-r border-slate-200/80 flex flex-col justify-between transition-all duration-200 ease-out shrink-0 overflow-hidden ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        } ${collapsed ? 'lg:w-0 lg:border-r-0' : 'w-[260px]'}`}
      >
        <div className="p-3 flex flex-col gap-2.5 min-h-0 flex-1 w-[260px]">
          <div className="flex items-center justify-between px-1.5 py-1">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-7 h-7 rounded-lg bg-slate-900 text-white flex items-center justify-center shrink-0">
                <Sparkles className="w-3.5 h-3.5 text-sky-400" />
              </div>
              <span className="font-bold text-[15px] tracking-tight text-slate-900 truncate">
                TanyaPasal
              </span>
              <span className="px-1.5 py-0.5 rounded-md bg-slate-200/70 text-[10px] font-mono font-medium text-slate-600">
                RAG
              </span>
            </div>

            <button
              type="button"
              onClick={onToggleCollapse}
              title="Ciutkan sidebar"
              className="hidden lg:inline-flex p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 transition cursor-pointer"
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={onCloseMobile}
              title="Tutup menu"
              className="lg:hidden p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 transition"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <button
            type="button"
            onClick={onNewSession}
            className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl bg-white hover:bg-slate-100/80 border border-slate-200/90 text-slate-800 text-[13px] font-semibold transition cursor-pointer group"
          >
            <span className="flex items-center gap-2">
              <Plus className="w-4 h-4 text-sky-600" />
              <span>Percakapan Baru</span>
            </span>
            <span className="text-[10px] font-mono text-slate-400 group-hover:text-slate-500">
              ⌘K
            </span>
          </button>

          <div className="flex-1 overflow-y-auto pr-0.5 mt-2 space-y-1">
            <div className="px-2 pb-1 flex items-center justify-between">
              <span className="text-[11px] font-medium text-slate-400">Riwayat Sesi</span>
              <span className="text-[10px] text-slate-400">Browser</span>
            </div>
            <div className="space-y-0.5">
              {sessions.map((session) => {
                const active = session.id === activeSessionId;
                return (
                  <div
                    key={session.id}
                    className={`group flex items-center justify-between rounded-xl px-2.5 py-2 text-xs transition cursor-pointer ${
                      active
                        ? 'bg-slate-200/75 text-slate-900 font-semibold'
                        : 'text-slate-600 hover:bg-slate-200/45 hover:text-slate-900'
                    }`}
                    onClick={() => onSelectSession(session.id)}
                  >
                    <div className="truncate pr-2">
                      <div className="truncate">{session.title}</div>
                      <div className="text-[10px] text-slate-400 font-normal">
                        {session.updatedAt}
                      </div>
                    </div>
                    {sessions.length > 1 && (
                      <button
                        type="button"
                        aria-label={`Hapus sesi ${session.title}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          onDeleteSession(session.id);
                        }}
                        className="opacity-0 group-hover:opacity-100 p-1 rounded-md text-slate-400 hover:text-rose-600 hover:bg-white transition"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <div className="p-3 border-t border-slate-200/80 space-y-2 w-[260px]">
          <button
            type="button"
            onClick={onOpenCorpusModal}
            className="w-full flex items-center justify-between px-3 py-2.5 rounded-xl bg-white hover:bg-sky-50/70 border border-slate-200/90 hover:border-sky-200 text-left transition group cursor-pointer"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-lg bg-sky-50 text-sky-600 flex items-center justify-center shrink-0 group-hover:bg-sky-600 group-hover:text-white transition">
                <BookOpenCheck className="w-3.5 h-3.5" />
              </div>
              <div className="truncate">
                <div className="text-xs font-semibold text-slate-800 truncate">
                  Daftar Peraturan ({documentsCount})
                </div>
                <div className="text-[10.5px] text-slate-400">
                  {totalChunks > 0 ? `${totalChunks} pasal terindeks` : 'Katalog korpus JDIH'}
                </div>
              </div>
            </div>
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-sky-600 shrink-0" />
          </button>

          <div className="px-2 py-1 flex items-center justify-between text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              <span>Korpus JDIH aktif</span>
            </span>
            <span className="font-mono text-[10px]">{lastUpdatedLabel}</span>
          </div>
        </div>
      </aside>
    </>
  );
}
