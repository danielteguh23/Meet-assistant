# Meet Assistant

Asisten meeting lokal untuk Windows yang menangkap output audio sistem secara langsung melalui WASAPI Loopback, mendeteksi jeda bicara lawan bicara, lalu menampilkan transkrip bahasa Inggris, terjemahan bahasa Indonesia, dan dua opsi balasan bahasa Inggris melalui Gemini API.

## Prasyarat

- Windows 10 atau Windows 11 (diperlukan untuk perangkat audio WASAPI Loopback)
- Python 3.11 atau versi lebih baru
- API key aktif dari Google AI Studio (`GEMINI_API_KEY`)

## Instalasi

1. Buka PowerShell di folder proyek `meet-assistant`, lalu buat dan aktifkan virtual environment (`venv`):

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

2. Instal seluruh dependensi Python:

   ```powershell
   pip install -r requirements.txt
   ```

3. Salin `.env.example` menjadi `.env` (jika belum ada), lalu isi `GEMINI_API_KEY` dengan kunci API milik Anda:

   ```powershell
   Copy-Item .env.example .env
   ```

   Isi file `.env`:

   ```env
   GEMINI_API_KEY=isi_api_key_gemini_anda_di_sini
   ```

## Menjalankan Aplikasi

Jalankan aplikasi dari root folder proyek menggunakan perintah berikut:

```powershell
python -m backend.main
```

Perintah tersebut akan membuka jendela overlay desktop **Meet Assistant Overlay** secara langsung di atas aplikasi meeting dengan pengaturan bawaan:

- **Tersembunyi saat Screen Share**: Menggunakan Windows API `WDA_EXCLUDEFROMCAPTURE` sehingga jendela overlay tidak ikut terekam atau terlihat saat Anda melakukan *screen share* di Zoom, Google Meet, Microsoft Teams, Discord, atau OBS.
- **Transparan & Always on Top**: Jendela tampil sedikit transparan (default `85%`, dapat diatur `45% - 100%` lewat slider **Window Opacity** di menu **Settings**) dan otomatis berada di lapisan paling atas tanpa memerlukan PowerToys.

Jika Anda ingin menjalankan server tanpa jendela desktop (untuk dibuka di browser biasa di `http://127.0.0.1:8000`), gunakan:

```powershell
python -m backend.main --server-only
```

## Kontrol Antarmuka

- **Live Feed / Notulen**: Tab **Live Feed** menampilkan transkrip dan opsi balasan secara real-time, sedangkan tab **Notulen** mencatat otomatis setiap pertanyaan beserta ringkasan jawabannya, permintaan fitur dari klien, dan poin keputusan penting (bisa ditambah manual, disalin ke clipboard lewat **Copy All**, atau diunduh sebagai file Markdown lewat **Export .md**).
- **Pause / Resume**: Menjeda atau melanjutkan penangkapan audio sistem tanpa menutup koneksi.
- **Settings**: Membuka panel pengaturan untuk mengubah *Meeting Context*, menyesuaikan sensitivitas *Volume Threshold*, mengatur transparansi *Window Opacity*, mengaktifkan/menonaktifkan proteksi *Share: Hidden*, mengganti tema gelap atau terang, dan menghapus riwayat percakapan (*Clear*).
- **Kartu Percakapan**: Klik salah satu dari dua tombol opsi balasan bahasa Inggris untuk langsung menyalin kalimat tersebut ke clipboard.
