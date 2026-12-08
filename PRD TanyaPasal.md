# PRD TanyaPasal — Chatbot Regulasi Berbasis RAG

Dec 8, 2026 · @Dian

## Ringkasan

TanyaPasal adalah chatbot yang menjawab pertanyaan tentang peraturan dalam bahasa sehari-hari. Setiap jawaban selalu menyertakan kutipan pasal, nama dokumen, dan halaman PDF-nya. Kalau dasar hukumnya tidak ditemukan, chatbot menjawab "tidak ditemukan", bukan menebak. Korpusnya peraturan publik tentang kepelabuhanan, perizinan usaha perairan, dan tarif PNBP. Ini proyek portofolio yang dibangun 100% dengan layanan gratis.

Masalah yang diselesaikan:

- Aturan tersebar di puluhan PDF, sebagian hasil scan, dan saling merujuk atau mengubah satu sama lain.
- Staf dan pemohon perlu waktu lama untuk menemukan pasal yang tepat, misalnya syarat perpanjangan izin atau besaran tarif.
- Chatbot AI biasa bisa mengarang pasal. Tanpa kutipan, jawabannya tidak bisa diperiksa.

## Tujuan dan ukuran keberhasilan

Keberhasilan diukur dengan set uji 50 pertanyaan yang jawabannya sudah diketahui, bukan dengan kesan "jawabannya terdengar bagus". Set uji dijalankan ulang setiap kali ada perubahan pada chunking, embedding, atau prompt. Angka di bawah adalah target awal.

| Metrik | Cara mengukur | Target MVP |
| --- | --- | --- |
| Ketepatan pengambilan (hit@5) | Pasal yang benar ada di 5 potongan teratas | ≥ 85% |
| Ketepatan kutipan | Pasal yang dikutip benar-benar mendukung isi jawaban (diperiksa manual) | ≥ 90% |
| Menolak dengan benar | Pertanyaan di luar korpus dijawab "tidak ditemukan" | ≥ 90% dari 10 pertanyaan jebakan |
| Waktu jawaban | Dari kirim pertanyaan sampai jawaban selesai | ≤ 8 detik (median) |
| Biaya | Tagihan bulanan semua layanan | Rp0 |
| Layak dipamerkan | Demo live, README dengan tabel hasil evaluasi, video 2 menit | Selesai saat rilis |

## Pengguna dan user story

Ada tiga pengguna: staf yang menjawab pertanyaan publik, pemohon izin, dan admin yang mengelola dokumen. Persona di bawah fiktif.

| Persona | Konteks | Kebutuhan utama |
| --- | --- | --- |
| Staf pelayanan (Rina, 30) | Menjawab pertanyaan pemohon lewat telepon dan loket | Menemukan pasal dalam hitungan detik, menyalin kutipan untuk balasan resmi |
| Pemohon / badan usaha (Pak Hendra, 45) | Mengurus izin dermaga atau TUKS, tidak terbiasa membaca peraturan | Penjelasan dalam bahasa sederhana yang tetap merujuk pasal asli |
| Admin dokumen (Dian) | Mengelola korpus peraturan | Unggah PDF baru, tandai peraturan yang dicabut, lihat hasil evaluasi |

| ID | Sebagai | Saya ingin … supaya … | Prioritas |
| --- | --- | --- | --- |
| US-01 | Pengguna | bertanya dalam bahasa sehari-hari, supaya tidak perlu tahu istilah hukum | MVP |
| US-02 | Pengguna | melihat kutipan pasal, nama dokumen, dan halaman di setiap jawaban, supaya bisa memeriksanya | MVP |
| US-03 | Pengguna | mengklik kutipan lalu membuka PDF tepat di halamannya, supaya bisa membaca konteks lengkapnya | MVP |
| US-04 | Pengguna | mendapat jawaban "tidak ditemukan" kalau dasarnya tidak ada, supaya tidak tertipu jawaban karangan | MVP |
| US-05 | Pengguna | mengajukan pertanyaan lanjutan dalam satu percakapan, supaya tidak mengulang konteks | MVP |
| US-06 | Pengguna | menyaring pencarian per dokumen atau topik, supaya hasilnya lebih tepat | MVP |
| US-07 | Admin | mengunggah PDF dan memproses ulang korpus dengan satu perintah, supaya korpus mudah diperbarui | MVP |
| US-08 | Admin | menjalankan set uji dan melihat skornya, supaya tahu perubahan mana yang memperbaiki atau merusak | MVP |
| US-09 | Pengguna | diberi tahu kalau peraturan yang dikutip sudah diubah atau dicabut, supaya tidak memakai aturan lama | Nanti |
| US-10 | Staf | menyalin jawaban dalam format surat balasan, supaya pekerjaan lebih cepat | Nanti |
| US-11 | Admin | melihat pertanyaan yang sering tidak terjawab, supaya tahu dokumen apa yang perlu ditambah | Nanti |

## Ruang lingkup

MVP mengutamakan ketepatan kutipan di korpus kecil (15–25 peraturan). Jumlah dokumen dan fitur bisa bertambah setelah skor evaluasi tercapai.

**MVP (v1)**

- Pipeline ingest: PDF → teks (dengan OCR untuk hasil scan) → dipotong per pasal/ayat → embedding → disimpan di pgvector
- Pencarian hibrida (vektor + kata kunci) dengan filter dokumen
- Jawaban streaming yang wajib berkutipan, dengan aturan "tidak ditemukan"
- Penampil PDF yang langsung lompat ke halaman pasal
- Riwayat percakapan per sesi (tanpa login)
- Set uji 50 pertanyaan + skrip evaluasi + tabel skor di README

**Nanti (v2)**

- Pelacakan status peraturan (diubah/dicabut) dan relasi antarperaturan (US-09)
- Reranker untuk meningkatkan ketepatan
- Format jawaban surat balasan (US-10), dasbor pertanyaan tak terjawab (US-11)
- Integrasi dengan SurveiLapang, misalnya tombol "cek aturan" di detail survei

**Tidak dikerjakan**

- Nasihat hukum: aplikasi hanya membantu menemukan dan merangkum isi pasal
- Menyimpan data pribadi pemohon
- Model yang di-fine-tune sendiri

## Kebutuhan

Aturan inti sistem: LLM hanya boleh menjawab dari potongan pasal yang diberikan, dan setiap kalimat klaim harus menunjuk ke salah satu potongan itu.

### Fungsional

| Kode | Modul | Kebutuhan | Story |
| --- | --- | --- | --- |
| F-01 | Ekstraksi | PDF teks dibaca dengan PyMuPDF; PDF scan dibaca dengan OCR Tesseract bahasa Indonesia. Nomor halaman asli disimpan. | US-07 |
| F-02 | Chunking | Dipotong per pasal (regex "Pasal \\d+"); pasal panjang dipecah per ayat. Metadata: jenis, nomor, tahun, judul peraturan, bab, pasal, ayat, halaman. Bagian Penjelasan ditandai terpisah. | US-02 |
| F-03 | Embedding | Semua potongan di-embed dengan model multilingual dan disimpan di pgvector; proses ingest bisa diulang tanpa membuat duplikat. | US-07 |
| F-04 | Pencarian | Hibrida: vektor (pgvector) + kata kunci (full-text search PostgreSQL), digabung dengan Reciprocal Rank Fusion. Pertanyaan yang menyebut "Pasal 12 PP X" langsung dicocokkan ke metadata. Bisa difilter per dokumen. | US-01, US-06 |
| F-05 | Penyusunan jawaban | Prompt sistem mewajibkan kutipan bernomor \[1\], \[2\] yang mengacu ke potongan; kalau tidak ada potongan relevan (skor di bawah ambang), jawab "tidak ditemukan" beserta saran kata kunci. | US-02, US-04 |
| F-06 | Validasi kutipan | Setelah jawaban dibuat, sistem memeriksa bahwa setiap nomor kutipan memang ada di potongan yang dikirim; kutipan fiktif dibuang dan dicatat. | US-04 |
| F-07 | Percakapan | Pertanyaan lanjutan ditulis ulang menjadi pertanyaan mandiri sebelum dicari; riwayat disimpan per sesi di browser. | US-05 |
| F-08 | Antarmuka | Jawaban streaming, kartu kutipan (dokumen, pasal, halaman), penampil PDF.js yang lompat ke halaman pasal, tombol salin. | US-03 |
| F-09 | Evaluasi | Skrip yang menjalankan 50 pertanyaan uji, menghitung hit@5 dan tingkat penolakan, lalu menyimpan hasilnya ke CSV. | US-08 |
| F-10 | Admin | Perintah CLI `ingest` dan `eval`; daftar dokumen dalam korpus beserta jumlah potongannya. | US-07, US-08 |

### Non-fungsional

| Aspek | Target |
| --- | --- |
| Biaya | Rp0: semua layanan memakai paket gratis; kalau kuota habis, aplikasi menampilkan pesan yang jelas, bukan error mentah |
| Ketergantungan penyedia | Pemanggilan LLM dan embedding lewat satu lapisan adapter, jadi ganti Gemini ke Groq atau model lain cukup lewat konfigurasi |
| Keamanan | Kunci API hanya di backend; batasi jumlah permintaan per IP; teks di dalam dokumen diperlakukan sebagai data, bukan perintah untuk LLM |
| Privasi | Tidak menyimpan data pribadi; ada peringatan agar pengguna tidak mengetik data pribadi, karena prompt di paket gratis bisa dipakai penyedia untuk melatih model |
| Transparansi | Disclaimer "bukan nasihat hukum" di setiap jawaban; tanggal korpus terakhir diperbarui tampil di antarmuka |
| Kualitas kode | Python dengan type hints, ruff, pytest; TypeScript strict di frontend; CI GitHub Actions menjalankan test dan evaluasi kecil |

## Tech stack

Semua komponen memakai paket gratis. Gemini dipakai untuk menyusun jawaban sekaligus embedding, dan Groq menjadi cadangan kalau kuota Gemini habis. Batas kuota paket gratis bisa berubah sewaktu-waktu, jadi cek halaman limit di konsol masing-masing sebelum mulai.

| Lapisan | Pilihan | Catatan |
| --- | --- | --- |
| Ekstraksi PDF | PyMuPDF + Tesseract (paket bahasa `ind`) | Gratis, dijalankan di laptop saat ingest |
| Embedding | Gemini Embedding (paket gratis) | Tidak perlu memuat model besar di server gratis yang RAM-nya kecil |
| LLM utama | Gemini Flash (paket gratis) | Data di paket gratis bisa dipakai Google untuk meningkatkan produknya; aman karena korpusnya dokumen publik |
| LLM cadangan | Groq (paket gratis, model open source) | Tanpa kartu kredit; kalau kuota habis hanya muncul error 429, tidak ada tagihan |
| Database | Supabase: PostgreSQL + pgvector + full-text search | Satu akun dengan SurveiLapang |
| Backend | Python + FastAPI | Ekosistem RAG terkuat; sejalan dengan target karier Odoo (Python) |
| Orkestrasi | Kode sendiri (tanpa LangChain) | Lebih mudah dijelaskan saat wawancara, lebih sedikit "sihir" |
| Frontend | React + Vite + TypeScript + Tailwind, PDF.js | Sama dengan SurveiLapang |
| Hosting | Vercel (frontend), Render atau Hugging Face Spaces (FastAPI) | Server gratis biasanya tidur saat sepi; permintaan pertama lebih lambat |
| Evaluasi & CI | pytest, skrip evaluasi sendiri, GitHub Actions | Tabel skor otomatis diperbarui di README |

## Alur RAG

Sistem punya dua jalur. Jalur ingest dijalankan sekali di laptop setiap kali korpus berubah, dan jalur tanya-jawab berjalan di server untuk setiap pertanyaan.

&#91;embedded content: Alur RAG TanyaPasal · jalur ingest dan jalur tanya-jawab\]

Kalau tidak ada pasal yang cukup mirip, sistem berhenti di "Tidak ditemukan" tanpa memanggil LLM. Kalau ada, jawaban LLM tetap harus lolos validasi kutipan sebelum ditampilkan.

## Risiko dan pertanyaan terbuka

Risiko terbesar ada di kualitas data mentah, yaitu hasil OCR dan format pasal yang tidak seragam. Masalah di sini menurunkan ketepatan lebih banyak daripada pilihan model.

| Risiko | Dampak | Mitigasi |
| --- | --- | --- |
| Hasil OCR PDF scan buruk | Teks pasal salah, kutipan tidak cocok dengan PDF | Periksa manual hasil OCR; simpan versi teks yang sudah dikoreksi |
| Format pasal tidak seragam (Pasal 12A, angka romawi di peraturan perubahan) | Potongan teks terbelah atau tergabung | Unit test chunking untuk minimal 5 format pasal yang berbeda |
| Pasal sudah diubah oleh peraturan lain | Jawaban memakai aturan lama | MVP: tampilkan tahun peraturan + peringatan "periksa perubahan"; v2: relasi antarperaturan |
| Kuota gratis habis saat demo | Chatbot berhenti menjawab | Jawaban contoh disimpan di cache, otomatis pindah ke Groq, batasi permintaan per IP |
| LLM mengarang kutipan | Kepercayaan rusak | Validasi kutipan (F-06), temperature rendah, 10 pertanyaan jebakan di set uji |

**Pertanyaan terbuka**

- [ ] Daftar final 15–25 peraturan, dipilih dari JDIH di tahap M0
- [ ] Cukup tanpa login di MVP, atau perlu akun untuk menyimpan riwayat?
- [ ] Jawaban hanya dalam bahasa Indonesia, atau juga bahasa Inggris untuk perekrut asing?

## Milestone

TanyaPasal dikerjakan setelah SurveiLapang rilis (17 Januari 2027), dalam lima tahap mingguan, dan siap didemokan 21 Februari 2027. Set uji ditulis di tahap pertama, sebelum ada kode, supaya setiap tahap berikutnya punya ukuran keberhasilan yang jelas.

1. **R0 · Korpus dan set uji (18–24 Jan):** pilih dan unduh peraturan dari JDIH, tulis 50 pertanyaan uji beserta pasal jawabannya, termasuk 10 pertanyaan jebakan.
2. **R1 · Ingest (25–31 Jan):** ekstraksi teks + OCR, chunking per pasal dengan unit test, embedding ke pgvector.
3. **R2 · Pencarian (1–7 Feb):** pencarian hibrida + filter, ukur hit@5 pertama sebagai patokan awal, lalu perbaiki chunking sampai ≥ 85%.
4. **R3 · Jawaban (8–14 Feb):** prompt berkutipan, aturan "tidak ditemukan", validasi kutipan, cadangan Groq, endpoint streaming FastAPI.
5. **R4 · Antarmuka dan rilis (15–21 Feb):** UI chat, kartu kutipan, PDF.js, deploy, README dengan tabel skor, video demo.

## Sumber

- [Gemini API pricing](https://ai.google.dev/pricing): paket gratis untuk input dan output, dan data paket gratis dipakai untuk meningkatkan produk Google
- [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits): batas dihitung per project (RPM, TPM, RPD); kuota harian direset tengah malam waktu Pasifik
- [Groq: Do I get charged on the Free Plan?](https://community.groq.com/t/do-i-get-charged-for-anything-on-the-groq-free-plan/832): melebihi batas menghasilkan error 429, bukan tagihan
- [PRD SurveiLapang](https://claude.ai/artifact/5dTDhG1WwoC6E3fVDuLCF7)
