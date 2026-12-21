from pathlib import Path
import json
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_MEETING_CONTEXT = "General professional business meeting"
MODEL_NAME = "gemini-3.5-flash-lite"
MAX_HISTORY_TURNS = 6

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "en_transcript": {"type": "STRING"},
        "id_translation": {"type": "STRING"},
        "replies": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "notes": {
            "type": "OBJECT",
            "properties": {
                "category": {"type": "STRING"},
                "title": {"type": "STRING"},
                "points": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                },
            },
            "required": ["category", "title", "points"],
        },
    },
    "required": ["en_transcript", "id_translation", "replies", "notes"],
}


SYSTEM_INSTRUCTION = (
    "You are a natural, sharp bilingual meeting copilot helping the user follow live English meetings "
    "and reply like a real, confident teammate — clear, conversational, and never robotic or essay-like."
)


class GeminiAssistant:
    def __init__(self) -> None:
        api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        valid_key = api_key if (api_key and api_key != "your_api_key_here") else None
        # Defer client failure if .env has not been saved yet so the server can boot and hot-load it later.
        self._active_api_key: str | None = valid_key
        self.client: genai.Client | None = (
            genai.Client(api_key=valid_key) if valid_key else None
        )
        self.meeting_context: str = DEFAULT_MEETING_CONTEXT
        self.history: list[str] = []

    def set_context(self, context: str) -> None:
        cleaned = context.strip()
        self.meeting_context = cleaned if cleaned else DEFAULT_MEETING_CONTEXT

    def clear_history(self) -> None:
        self.history.clear()

    def _get_client(self) -> genai.Client:
        load_dotenv(dotenv_path=ENV_PATH, override=True)
        api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if not api_key or api_key == "your_api_key_here":
            raise RuntimeError(
                "GEMINI_API_KEY belum tersimpan di file .env (masih berisi placeholder). Simpan file .env (Ctrl+S) lalu coba bicara lagi."
            )
        if self.client is None or self._active_api_key != api_key:
            self.client = genai.Client(api_key=api_key)
            self._active_api_key = api_key
        return self.client

    def _build_prompt(self) -> str:
        history_block = (
            "\n".join(f"- {turn}" for turn in self.history)
            if self.history
            else "(No previous turns yet)"
        )
        return (
            f"Meeting context / user role: {self.meeting_context}\n"
            f"Recent conversation turns (oldest to newest):\n{history_block}\n\n"
            "Listen carefully to the attached audio clip from the other participant and return JSON with:\n"
            "1. 'en_transcript': full, accurate English transcription of everything spoken. "
            "If the audio contains only background noise or no intelligible speech, return an empty string.\n"
            "2. 'id_translation': natural, easy-to-scan Indonesian translation capturing the speaker's real meaning "
            "(keep common tech terms like API, deploy, deadline, sprint, scaling in English; empty string if en_transcript is empty).\n"
            "3. 'replies': array of exactly 2 natural, spoken-English reply options that sound like a real human talking on Zoom/Google Meet "
            "(empty array if en_transcript is empty). Follow these rules:\n"
            "   - Reply 1 (Quick & Natural): 1 to 2 crisp sentences (roughly 15 to 35 words). Direct, warm, and effortless to say right away.\n"
            "   - Reply 2 (Clear & Proactive): 2 to 3 concise sentences (roughly 35 to 60 words). Adds one concrete detail, suggestion, or short follow-up question.\n"
            "   - Spoken style: always use natural contractions (we're, I'd, that's, don't, let's, we've) and everyday workplace phrasing. "
            "Write prose meant to be spoken aloud — no markdown bullets, no stiff transitions, and no AI buzzwords "
            "(avoid 'furthermore', 'leverage', 'holistic', 'comprehensive', 'seamless', 'delve', 'align synergistically').\n"
            "4. 'notes': structured meeting minutes extracted from this turn (in clear, concise Indonesian so it is fast to review):\n"
            "   - 'category': choose ONE of 'Feature Request', 'Question & Answer', 'Action Item', 'Key Point', or 'None' "
            "(use 'None' only if en_transcript is empty or purely greeting/small talk with no substance).\n"
            "   - 'title': short descriptive heading summarizing the question, requested feature, or key topic (empty if category is 'None').\n"
            "   - 'points': array of 1 to 4 concise, actionable bullet strings:\n"
            "     * If the speaker asked a question: include 'Pertanyaan: ...' and 'Ringkasan Jawaban: ...' based on the best answer.\n"
            "     * If the client asked to build/change a feature: capture the feature goal, scope/acceptance criteria, constraints, and priority/deadline.\n"
            "     * If it is a key decision or action item: capture who, what, and key constraints.\n"
            "     * Return empty array [] if category is 'None'."
        )

    async def process_audio(self, wav_bytes: bytes) -> dict:
        try:
            client = self._get_client()
            audio_part = types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
            prompt = self._build_prompt()

            response = await client.aio.models.generate_content(
                model=MODEL_NAME,
                contents=[audio_part, prompt],
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=RESPONSE_SCHEMA,
                    temperature=0.55,
                    max_output_tokens=1024,
                ),
            )

            raw_text = (response.text or "").strip()
            if not raw_text:
                return {"error": "Respons kosong dari Gemini API."}

            parsed = json.loads(raw_text)
            en_transcript = str(parsed.get("en_transcript", "")).strip()
            id_translation = str(parsed.get("id_translation", "")).strip()
            raw_replies = parsed.get("replies", [])
            replies = (
                [str(item).strip() for item in raw_replies if str(item).strip()][:2]
                if isinstance(raw_replies, list)
                else []
            )

            raw_notes = parsed.get("notes")
            notes = {"category": "None", "title": "", "points": []}
            if isinstance(raw_notes, dict) and en_transcript:
                cat = str(raw_notes.get("category", "None")).strip()
                title = str(raw_notes.get("title", "")).strip()
                raw_points = raw_notes.get("points", [])
                points = (
                    [str(p).strip() for p in raw_points if str(p).strip()][:4]
                    if isinstance(raw_points, list)
                    else []
                )
                if cat and cat.lower() != "none" and (title or points):
                    notes = {
                        "category": cat,
                        "title": title or cat,
                        "points": points,
                    }

            if en_transcript:
                self.history.append(en_transcript)
                if len(self.history) > MAX_HISTORY_TURNS:
                    self.history = self.history[-MAX_HISTORY_TURNS:]

            return {
                "en_transcript": en_transcript,
                "id_translation": id_translation,
                "replies": replies,
                "notes": notes,
            }
        except Exception as e:
            return {"error": str(e)}
