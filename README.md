# TanyaPasal — Chatbot Regulasi Berbasis RAG

TanyaPasal adalah asisten tanya-jawab peraturan publik Indonesia (kepelabuhanan, perizinan usaha perairan, dan tarif PNBP) yang wajib menyertakan kutipan pasal, nama dokumen, dan nomor halaman PDF. Jika dasar hukum tidak ditemukan dalam korpus, sistem menjawab **"tidak ditemukan"**.

> **Disclaimer:** TanyaPasal hanya membantu menemukan dan merangkum isi pasal peraturan. Hasil jawaban bukan nasihat hukum resmi.

## Status Milestone

- [x] **R0 · Korpus & Set Uji:** Katalog 18 peraturan ([`data/corpus_manifest.json`](data/corpus_manifest.json)) dan 50 pertanyaan evaluasi termasuk 10 pertanyaan jebakan ([`data/eval_questions.json`](data/eval_questions.json)).
- [x] **R1 · Ingest & Skema DB:** Migrasi Supabase pgvector + FTS ([`supabase/migrations/0001_initial_schema.sql`](supabase/migrations/0001_initial_schema.sql)), ekstraksi PDF + OCR Tesseract (`ind`) + override teks koreksi, chunking per pasal/ayat/penjelasan, adapter embedding, CLI `ingest`, dan unit test.
- [x] **R2 · Pencarian Hibrida:** Pengukuran baseline `hit@5` ([`evaluator.py`](backend/tanyapasal/eval/evaluator.py)) dan hybrid search pgvector + FTS + RRF ([`searcher.py`](backend/tanyapasal/retrieval/searcher.py)).
- [x] **R3 · Jawaban & Validasi Kutipan:** Endpoint streaming FastAPI ([`app.py`](backend/tanyapasal/api/app.py)), validasi kutipan F-06 ([`validator.py`](backend/tanyapasal/generation/validator.py)), fallback Groq ([`llm.py`](backend/tanyapasal/generation/llm.py)).
- [x] **R4 · Antarmuka & CI:** Aplikasi React + Vite + Tailwind + PDF.js ([`frontend/`](frontend/)) dan workflow CI ([`ci.yml`](.github/workflows/ci.yml)).

## Menjalankan Lokal

1. Salin `.env.example` menjadi `.env` dan isi kredensial (`DATABASE_URL`, `GEMINI_API_KEY`, dan opsional `GROQ_API_KEY`).
2. Buat virtual environment & pasang dependensi backend:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
3. Jalankan backend FastAPI:
   ```powershell
   .\.venv\Scripts\uvicorn.exe tanyapasal.api.app:app --reload --port 8000
   ```
4. Jalankan frontend React + Vite (terminal terpisah):
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
5. Validasi korpus, jalankan test & linter:
   ```powershell
   .\.venv\Scripts\python.exe -m tanyapasal.cli eval-check
   .\.venv\Scripts\pytest.exe -v
   .\.venv\Scripts\ruff.exe check backend tests
   ```

## Tabel Hasil Evaluasi

| Metrik | Target MVP | Hasil Terkini | Catatan |
| --- | --- | --- | --- |
| Ketepatan pengambilan (`hit@5`) | ≥ 85% | *Menunggu PDF JDIH* | Jalankan `tanyapasal eval` setelah ingest korpus |
| Ketepatan kutipan | ≥ 90% | *Menunggu evaluasi live* | Validasi otomatis kutipan F-06 aktif |
| Menolak dengan benar (10 soal jebakan) | ≥ 90% | *Menunggu evaluasi live* | Guardrail ambang batas + tanpa panggil LLM |
| Waktu jawaban (median) | ≤ 8 detik | *Menunggu evaluasi live* | Streaming SSE aktif di `/api/chat/stream` |
