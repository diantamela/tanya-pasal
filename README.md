# TanyaPasal — Chatbot Regulasi Berbasis RAG

TanyaPasal adalah asisten tanya-jawab peraturan publik Indonesia (kepelabuhanan, perizinan usaha perairan, dan tarif PNBP) yang wajib menyertakan kutipan pasal, nama dokumen, dan nomor halaman PDF. Jika dasar hukum tidak ditemukan dalam korpus, sistem menjawab **"tidak ditemukan"**.

> **Disclaimer:** TanyaPasal hanya membantu menemukan dan merangkum isi pasal peraturan. Hasil jawaban bukan nasihat hukum resmi.

## Status Milestone

- [x] **R0 · Korpus & Set Uji:** Katalog 18 peraturan ([`data/corpus_manifest.json`](data/corpus_manifest.json)) dan 50 pertanyaan evaluasi termasuk 10 pertanyaan jebakan ([`data/eval_questions.json`](data/eval_questions.json)).
- [x] **R1 · Ingest & Skema DB:** Migrasi Supabase pgvector + FTS ([`supabase/migrations/0001_initial_schema.sql`](supabase/migrations/0001_initial_schema.sql)), ekstraksi PDF + OCR Tesseract (`ind`) + override teks koreksi, chunking per pasal/ayat/penjelasan, adapter embedding, CLI `ingest`, dan unit test.
- [ ] **R2 · Pencarian Hibrida:** Pengukuran baseline `hit@5` dan tuning chunking hingga ≥ 85%.
- [ ] **R3 · Jawaban & Validasi Kutipan:** Endpoint streaming FastAPI, validasi kutipan F-06, fallback Groq.
- [ ] **R4 · Antarmuka & Rilis:** Aplikasi React + Vite + Tailwind + PDF.js (porting dari [`prototipe_ui_interaktif_tanyapasal.html`](prototipe_ui_interaktif_tanyapasal.html)).

## Menjalankan Lokal (R0 & R1)

1. Salin `.env.example` menjadi `.env` dan isi kredensial bila ingin menjalankan mode live (Supabase + Gemini).
2. Buat virtual environment & pasang dependensi:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
3. Validasi korpus & set uji R0:
   ```powershell
   .\.venv\Scripts\python.exe -m tanyapasal.cli eval-check
   ```
4. Jalankan dry-run ingest untuk menguji ekstraksi & chunking tanpa koneksi DB/API:
   ```powershell
   .\.venv\Scripts\python.exe -m tanyapasal.cli ingest --dry-run
   ```
5. Jalankan test & linter:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest
   .\.venv\Scripts\python.exe -m ruff check backend tests
   ```

## Tabel Hasil Evaluasi

| Metrik | Target MVP | Hasil Terkini | Catatan |
| --- | --- | --- | --- |
| Ketepatan pengambilan (`hit@5`) | ≥ 85% | *Menunggu R2* | PDF korpus JDIH sedang dikumpulkan |
| Ketepatan kutipan | ≥ 90% | *Menunggu R3* | — |
| Menolak dengan benar (10 soal jebakan) | ≥ 90% | *Menunggu R3* | — |
| Waktu jawaban (median) | ≤ 8 detik | *Menunggu R3* | — |
