export interface CitationCard {
  index: number;
  document_id: string;
  doc_code: string;
  pasal: string;
  ayat: string | null;
  page_number: number;
  doc_tahun: number;
  status_peraturan: string;
  needs_update_warning: boolean;
  snippet: string;
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatResponse {
  found: boolean;
  effective_query: string;
  answer: string;
  citations: CitationCard[];
  reasoning_steps: string[];
  suggested_keywords: string[];
  removed_hallucinated_citations: number[];
  provider_used: string | null;
  disclaimer: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  found?: boolean;
  citations?: CitationCard[];
  reasoningSteps?: string[];
  suggestedKeywords?: string[];
  providerUsed?: string | null;
  disclaimer?: string;
  isStreaming?: boolean;
}

export interface ChatSession {
  id: string;
  title: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface CorpusDocument {
  id: string;
  code: string;
  judul: string;
  topik: string;
  tahun: number;
  status_peraturan: string;
  chunks_count: number;
  pdf_available?: boolean;
  updated_at?: string | null;
}

export interface PdfTarget {
  docId: string;
  docCode: string;
  docTitle: string;
  pasalLabel: string;
  pageNumber: number;
  snippet?: string;
}
