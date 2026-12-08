import type { ChatResponse, ChatTurn, CorpusDocument } from '../types';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export async function fetchDocuments(): Promise<CorpusDocument[]> {
  const res = await fetch(`${API_BASE}/api/documents`);
  if (!res.ok) {
    throw new Error(`Gagal memuat daftar peraturan (${res.status})`);
  }
  const data = (await res.json()) as { documents: CorpusDocument[] };
  return data.documents;
}

export function getDocumentPdfUrl(docId: string): string {
  return `${API_BASE}/api/documents/${encodeURIComponent(docId)}/pdf`;
}

export interface StreamHandlers {
  onStatus?: (info: { effective_query: string; chunks_found: number }) => void;
  onToken: (token: string) => void;
  onDone: (response: ChatResponse) => void;
  onError: (message: string) => void;
}

export async function streamChat(
  params: {
    question: string;
    history: ChatTurn[];
    filterDocumentIds?: string[] | null;
    filterTopic?: string | null;
  },
  handlers: StreamHandlers,
): Promise<void> {
  const response = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      question: params.question,
      history: params.history,
      filter_document_ids: params.filterDocumentIds ?? null,
      filter_topic: params.filterTopic ?? null,
      top_k: 5,
    }),
  });

  if (!response.ok) {
    let detail = `Gagal menghubungi server (${response.status}).`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (errJson.detail) detail = errJson.detail;
    } catch {
      // Abaikan parse JSON gagal
    }
    handlers.onError(detail);
    return;
  }

  if (!response.body) {
    handlers.onError('Stream respons tidak tersedia dari browser.');
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const processBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;

    const rawData = dataLines.join('\n');
    const parsed = JSON.parse(rawData) as unknown;

    if (eventName === 'status') {
      handlers.onStatus?.(parsed as { effective_query: string; chunks_found: number });
    } else if (eventName === 'token') {
      handlers.onToken((parsed as { text: string }).text);
    } else if (eventName === 'done') {
      handlers.onDone(parsed as ChatResponse);
    } else if (eventName === 'error') {
      handlers.onError((parsed as { detail?: string }).detail ?? 'Terjadi kesalahan streaming.');
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex = buffer.indexOf('\n\n');
    while (sepIndex !== -1) {
      const block = buffer.slice(0, sepIndex).trim();
      buffer = buffer.slice(sepIndex + 2);
      if (block) processBlock(block);
      sepIndex = buffer.indexOf('\n\n');
    }
  }

  if (buffer.trim()) {
    processBlock(buffer.trim());
  }
}
