# Meet Assistant

![Meet Assistant Thumbnail](assets/thumbnail.jpg)

A lightweight local Windows meeting assistant that captures system audio output via **WASAPI Loopback**, detects speaker pauses, and uses the **Gemini API** to display real-time English transcripts, natural Indonesian translations, two suggested English replies, and automatic meeting minutes.

## Demo

![Meet Assistant Live Demo](assets/demo.gif)

Watch the full-resolution clip: [demo.mp4](assets/demo.mp4)

## Features

- **System Audio Capture (WASAPI Loopback):** Captures meeting audio from your default Windows output device (Zoom, Google Meet, Microsoft Teams, Discord, etc.) without virtual audio cables.
- **Voice Activity Detection (VAD):** Detects speech pauses automatically before sending audio to Gemini for fast, responsive updates.
- **Real-Time Translation & Reply Suggestions:** Displays the original English transcript, Indonesian translation, and two context-aware English reply options with one-click copy.
- **Automatic Meeting Minutes (*Notulen*):** Logs questions with summarized answers, feature requests, action items, and key points automatically. Add notes manually, copy all as Markdown, or export to `.md`.
- **Slate Glass Floating Overlay:** Transparent, always-on-top desktop window (`pywebview` + WebView2) styled with a minimalist dark/light Slate Glass UI.
- **Hidden from Screen Share:** Uses the Windows `WDA_EXCLUDEFROMCAPTURE` API so the overlay stays invisible during screen sharing or recording (Zoom, Google Meet, Teams, Discord, OBS).

## Prerequisites

- Windows 10 or Windows 11 (required for WASAPI Loopback and `WDA_EXCLUDEFROMCAPTURE`)
- Python 3.11 or newer
- A valid Gemini API key from Google AI Studio (`GEMINI_API_KEY`)

## Installation

1. Clone the repository and open PowerShell in the project folder:

   ```powershell
   git clone https://github.com/danielteguh23/Meet-assistant.git
   cd Meet-assistant
   ```

2. Create and activate a virtual environment:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

3. Install Python dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and add your Gemini API key:

   ```powershell
   Copy-Item .env.example .env
   ```

   Edit `.env`:

   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   ```

## Usage

Run the desktop overlay from the project root:

```powershell
python -m backend.main
```

This launches the **Meet Assistant Overlay** window directly on top of your meeting app with:

- **Screen-share protection enabled** (`Share: Hidden`)
- **Always-on-top & transparent** (`85%` default opacity, adjustable from `45%` to `100%` in **Settings**)

To run in headless/server-only mode and open the UI in a regular browser at `http://127.0.0.1:8000`:

```powershell
python -m backend.main --server-only
```

## UI Controls

- **Live Feed / Notulen:** Switch between real-time transcripts with reply suggestions and auto-recorded meeting minutes (with **Copy All**, **Export .md**, collapsible **Add Manual Note**, and two-step **Clear** confirmation).
- **Pause / Resume:** Pause or resume system audio capture without closing the WebSocket connection.
- **Settings:** Adjust **Meeting Context**, **Volume Threshold** (VAD sensitivity), **Window Opacity**, **Share: Hidden / Visible** toggle, **Dark / Light** theme, and **Clear Feed**.
- **Reply Cards:** Click either suggested English reply button to copy it directly to your clipboard.

## License

This project is licensed under the [MIT License](LICENSE).
