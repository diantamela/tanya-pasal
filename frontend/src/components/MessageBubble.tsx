import { AlertTriangle, Check, ChevronDown, Copy, ExternalLink, FileWarning, Sparkles } from 'lucide-react';
import { useState } from 'react';
import type { ChatMessage, CitationCard } from '../types';

interface MessageBubbleProps {
  message: ChatMessage;
  onOpenCitation: (citation: CitationCard) => void;
  onSelectKeyword: (kw: string) => void;
}

export function MessageBubble({
  message,
  onOpenCitation,
  onSelectKeyword,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const [showSteps, setShowSteps] = useState(false);

  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-slate-100 px-4 py-3 text-[14.5px] text-slate-900 leading-relaxed">
          {message.content}
        </div>
      </div>
    );
  }

  const handleCopy = () => {
    const refs = (message.citations ?? [])
      .map((c) => `[${c.index}] ${c.doc_code}, ${c.pasal} (Hal. ${c.page_number})`)
      .join('\n');
    const text = refs ? `${message.content}\n\nSumber:\n${refs}` : message.content;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  const renderTextWithInlineCitations = (text: string) => {
    const parts = text.split(/(\[\d+\]|\*\*[^*]+\*\*)/g);
    const citationMap = new Map((message.citations ?? []).map((c) => [c.index, c]));

    return parts.map((part, idx) => {
      const citeMatch = /^\[(\d+)\]$/.exec(part);
      if (citeMatch) {
        const citeIndex = Number(citeMatch[1]);
        const card = citationMap.get(citeIndex);
        if (!card) {
          return <span key={idx}>{part}</span>;
        }
        return (
          <button
            key={idx}
            type="button"
            onClick={() => onOpenCitation(card)}
            title={`${card.doc_code} · ${card.pasal} (Hal. ${card.page_number})`}
            className="inline-flex items-center justify-center px-1.5 py-0.5 mx-0.5 rounded-md bg-sky-50 hover:bg-sky-600 text-sky-700 hover:text-white border border-sky-200 font-mono text-[11px] font-semibold transition cursor-pointer align-baseline"
          >
            [{citeIndex}]
          </button>
        );
      }
      const boldMatch = /^\*\*([^*]+)\*\*$/.exec(part);
      if (boldMatch) {
        return <strong key={idx}>{boldMatch[1]}</strong>;
      }
      return <span key={idx}>{part}</span>;
    });
  };

  const renderContent = (text: string) => {
    const lines = text.split('\n');
    const blocks: Array<{ type: 'list'; items: string[] } | { type: 'line'; text: string }> = [];

    for (const line of lines) {
      const bulletMatch = /^\s*[*-]\s+(.*)$/.exec(line);
      if (bulletMatch) {
        const last = blocks[blocks.length - 1];
        if (last && last.type === 'list') {
          last.items.push(bulletMatch[1]);
        } else {
          blocks.push({ type: 'list', items: [bulletMatch[1]] });
        }
      } else {
        blocks.push({ type: 'line', text: line });
      }
    }

    return blocks.map((block, idx) => {
      if (block.type === 'list') {
        return (
          <ul key={idx} className="list-disc pl-5 space-y-1 my-1.5">
            {block.items.map((item, i) => (
              <li key={i}>{renderTextWithInlineCitations(item)}</li>
            ))}
          </ul>
        );
      }
      return (
        <span key={idx}>
          {renderTextWithInlineCitations(block.text)}
          {'\n'}
        </span>
      );
    });
  };

  return (
    <div className="flex items-start gap-3">
      <div className="w-7 h-7 rounded-lg bg-slate-900 text-white flex items-center justify-center shrink-0 mt-0.5">
        <Sparkles className="w-3.5 h-3.5 text-sky-400" />
      </div>

      <div className="flex-1 min-w-0 space-y-3">
        {message.reasoningSteps && message.reasoningSteps.length > 0 && (
          <div>
            <button
              type="button"
              onClick={() => setShowSteps((v) => !v)}
              className="inline-flex items-center gap-1.5 text-[11.5px] font-medium text-slate-400 hover:text-slate-600 transition cursor-pointer"
            >
              <span>Proses pencarian &amp; verifikasi pasal</span>
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform ${showSteps ? 'rotate-180' : ''}`}
              />
            </button>
            {showSteps && (
              <ul className="mt-1.5 pl-3 border-l-2 border-slate-200 space-y-1 text-[11.5px] text-slate-500">
                {message.reasoningSteps.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {message.found === false ? (
          <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4 space-y-3">
            <div className="flex items-start gap-2.5 text-amber-900">
              <FileWarning className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
              <div className="text-[14px] leading-relaxed">{message.content}</div>
            </div>
            {message.suggestedKeywords && message.suggestedKeywords.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {message.suggestedKeywords.map((kw) => (
                  <button
                    key={kw}
                    type="button"
                    onClick={() => onSelectKeyword(kw)}
                    className="px-2.5 py-1 rounded-full bg-white hover:bg-amber-100/70 border border-amber-200 text-xs font-medium text-amber-900 transition cursor-pointer"
                  >
                    {kw}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="text-[15px] leading-relaxed text-slate-800 whitespace-pre-wrap">
            {renderContent(message.content)}
            {message.isStreaming && (
              <span className="inline-block w-2 h-2 ml-1 rounded-full bg-sky-600 animate-pulse" />
            )}
          </div>
        )}

        {message.citations && message.citations.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
            {message.citations.map((cite) => (
              <button
                key={`${cite.index}-${cite.document_id}-${cite.page_number}`}
                type="button"
                onClick={() => onOpenCitation(cite)}
                className="text-left p-3 rounded-xl bg-[#F9FAFB] hover:bg-sky-50/60 border border-slate-200/90 hover:border-sky-300 transition group cursor-pointer space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold text-sky-700">
                    <span className="px-1.5 py-0.5 rounded bg-sky-100">[{cite.index}]</span>
                    <span className="truncate">{cite.doc_code}</span>
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10.5px] font-mono text-slate-500 shrink-0">
                    Hal. {cite.page_number}
                    <ExternalLink className="w-3 h-3 opacity-0 group-hover:opacity-100 text-sky-600 transition" />
                  </span>
                </div>
                <div className="text-xs font-semibold text-slate-800">{cite.pasal}</div>
                <p className="text-[11.5px] text-slate-500 line-clamp-2 leading-snug">
                  {cite.snippet}
                </p>
                {cite.needs_update_warning && (
                  <div className="inline-flex items-center gap-1 text-[10.5px] font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded-md">
                    <AlertTriangle className="w-3 h-3" />
                    Periksa perubahan terbaru
                  </div>
                )}
              </button>
            ))}
          </div>
        )}

        {!message.isStreaming && message.content && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-slate-400">
            <span>
              {message.disclaimer ??
                'Ringkasan informatif berdasarkan pasal peraturan, bukan nasihat hukum resmi.'}
            </span>
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg hover:bg-slate-100 text-slate-500 hover:text-slate-800 transition cursor-pointer"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-600" />
                  <span className="text-emerald-700 font-medium">Tersalin</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>Salin jawaban</span>
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
