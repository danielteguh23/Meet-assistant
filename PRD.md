# Product Requirements Document (PRD)
**Project Name:** Real-Time Meeting Voice Translator & Reply Assistant  
**Target Platform:** Windows (Local Personal Use)  
**Primary Tech Stack:** Python (FastAPI, PyAudioWPatch, Google GenAI SDK), HTML/CSS/Vanilla JS (WebSocket)

---

## 1. Overview & Objective
Membangun aplikasi asisten *meeting* berbasis web lokal (*localhost*) untuk penggunaan pribadi di Windows. Aplikasi ini menangkap output audio sistem (suara lawan bicara dari Zoom/Google Meet/Teams) secara *real-time* menggunakan **WASAPI Loopback**, mendeteksi jeda bicara (*Voice Activity Detection*), lalu mengirimkannya ke **Gemini API** untuk mendapatkan:
1. Transkrip bahasa Inggris dari lawan bicara.
2. Terjemahan singkat dan natural ke dalam bahasa Indonesia.
3. Dua opsi kalimat balasan dalam bahasa Inggris yang relevan dengan konteks *meeting*.

---

## 2. Core Functional Requirements

### 2.1 Audio Capture & VAD (Windows Loopback)
- **System Audio Capture:** Menggunakan `pyaudiowpatch` untuk menangkap suara dari perangkat output default Windows (*WASAPI Loopback*) tanpa memerlukan *virtual audio cable* eksternal.
- **Voice Activity Detection (VAD):**
  - Menghitung rata-rata amplitudo (*volume*) audio per *chunk*.
  - Mulai merekam ketika volume melewati `SILENCE_THRESHOLD`.
  - Menghentikan rekaman dan memproses audio ketika terjadi jeda hening selama `SILENCE_DURATION` (default: `1.2` detik).
  - Mengabaikan rekaman dengan durasi di bawah `MIN_AUDIO_DURATION` (default: `1.0` detik) untuk menghindari pengiriman suara batuk, tawa, atau gumaman singkat ke API.
- **Toggle Pause/Resume:** Pengguna dapat menjeda atau melanjutkan proses pendengaran audio dari antarmuka web melalui WebSocket.

### 2.2 AI Processing (Gemini API)
- **Model:** Menggunakan `gemini-3.5-flash-lite` melalui SDK resmi `google-genai` secara asinkron (`client.aio`).
- **Multimodal Direct Audio:** Mengirimkan buffer audio format `.wav` langsung ke Gemini API tanpa melalui layanan STT terpisah untuk meminimalkan latensi.
- **Context Awareness:**
  - Menyimpan *sliding window* riwayat percakapan (maksimal 5–6 giliran bicara terakhir) di memori.
  - Menerima input konteks khusus dari pengguna (contoh: *"Technical Interview Full-Stack Developer"* atau *"Daily Standup"*) untuk menyesuaikan gaya bahasa saran balasan.
- **Structured JSON Output:** Memaksa respons menggunakan `response_mime_type="application/json"` dengan skema:
  ```json
  {
    "en_transcript": "string",
    "id_translation": "string",
    "replies": ["string", "string"]
  }
  ```

### 2.3 Real-Time Overlay UI (Frontend)
- **Minimalist Dark Mode:** Desain ringkas dengan kontras tinggi yang nyaman dibaca saat jendela browser diperkecil dan ditempatkan di sudut layar (*Always-on-Top*).
- **Control Bar:**
  - Tombol **Pause / Resume** status pendengaran dengan indikator visual (aktif/jeda).
  - Input teks **Meeting Context** untuk mengatur peran/topik *meeting* secara *real-time*.
  - Tombol **Clear History** untuk menghapus riwayat percakapan di layar dan memori.
  - Slider sederhana untuk mengatur sensitivitas mikrofon/speaker (`SILENCE_THRESHOLD`).
- **Live Feed Cards:**
  - Menampilkan kartu terbaru di bagian paling atas (*prepend*).
  - Setiap kartu memuat: transkrip asli (EN), terjemahan (ID), dan 2 tombol opsi balasan (EN) yang dapat diklik untuk menyalin teks ke *clipboard* dengan notifikasi visual *"Copied!"*.

---

## 3. Non-Functional Requirements
- **Latency:** Total waktu dari lawan bicara berhenti berbicara hingga kartu muncul di layar maksimal **1.5 – 2.5 detik**.
- **Resource Efficiency:** Tidak menjalankan model ML berat di CPU/GPU lokal agar tidak mengganggu performa aplikasi *video conference*.
- **Error Handling:** Jika terjadi *rate limit* atau gangguan jaringan pada Gemini API, aplikasi tidak boleh *crash* dan harus menampilkan pesan status ringan di UI.

---

## 4. Directory Structure
```text
meet-assistant/
├── .env                  # GEMINI_API_KEY
├── .env.example          # Template environment variables
├── requirements.txt      # Dependencies
├── backend/
│   ├── main.py           # FastAPI app, WebSocket manager, static file server
│   ├── audio_engine.py   # WASAPI Loopback capture & VAD logic
│   └── gemini_service.py # Gemini API integration & context memory
└── frontend/
    └── index.html        # Single-file UI (HTML + CSS + JS)
```