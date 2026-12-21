import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
import uvicorn

from backend.audio_engine import WindowsLoopbackRecorder
from backend.gemini_service import GeminiAssistant
from backend.window_overlay import OverlayWindowController

ROOT_DIR = Path(__file__).resolve().parent.parent
INDEX_HTML_PATH = ROOT_DIR / "frontend" / "index.html"
OVERLAY_TITLE = "Meet Assistant Overlay"


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        if not self.connections:
            return
        stale: list[WebSocket] = []
        for ws in list(self.connections):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.connections.discard(ws)


class AppCoordinator:
    def __init__(self) -> None:
        self.ws_manager = ConnectionManager()
        self.assistant = GeminiAssistant()
        self.audio_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=16)
        self.current_status: str = "listening"
        self.last_error: str | None = None
        self.notes: list[dict[str, Any]] = []
        self._note_seq: int = 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._worker_task: asyncio.Task[None] | None = None
        self.recorder = WindowsLoopbackRecorder(
            on_audio_ready=self.enqueue_audio,
            on_status=self.handle_recorder_status,
        )
        self.window_controller = OverlayWindowController(
            default_opacity=85,
            capture_protected=True,
        )

    def add_note(
        self,
        category: str,
        title: str,
        points: list[str],
        transcript: str = "",
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        self._note_seq += 1
        entry = {
            "id": self._note_seq,
            "timestamp": timestamp or datetime.now().strftime("%H:%M:%S"),
            "category": category.strip() or "Key Point",
            "title": title.strip() or "Catatan Meeting",
            "points": [p.strip() for p in points if p.strip()],
            "transcript": transcript.strip(),
        }
        self.notes.append(entry)
        return entry

    def delete_note(self, note_id: int) -> bool:
        before = len(self.notes)
        self.notes = [n for n in self.notes if n["id"] != note_id]
        return len(self.notes) < before

    def clear_notes(self) -> None:
        self.notes.clear()

    def export_notes_markdown(self) -> str:
        lines = [
            "# Notulen Meeting",
            "",
            f"- **Konteks:** {self.assistant.meeting_context}",
            f"- **Tanggal:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- **Total Catatan:** {len(self.notes)}",
            "",
        ]
        if not self.notes:
            lines.append("Belum ada catatan yang tersimpan.")
            return "\n".join(lines)

        for idx, note in enumerate(self.notes, start=1):
            lines.append(f"## {idx}. [{note['category']}] {note['title']}")
            lines.append(f"- Waktu: {note['timestamp']}")
            for pt in note.get("points", []):
                lines.append(f"- {pt}")
            if note.get("transcript"):
                lines.append(f"- Sumber (EN): \"{note['transcript']}\"")
            lines.append("")
        return "\n".join(lines)

    def build_status_payload(
        self,
        msg_type: str = "status",
        status_override: str | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        status = status_override or self.current_status
        payload: dict[str, Any] = {
            "type": msg_type,
            "status": status,
            "is_paused": self.recorder.is_paused,
            "threshold": self.recorder.silence_threshold,
            "context": self.assistant.meeting_context,
            "device": self.recorder.device_name,
            "opacity": self.window_controller.opacity,
            "capture_protected": self.window_controller.capture_protected,
            "protection_active": self.window_controller.protection_active,
            "message": message,
        }
        if msg_type == "state":
            payload["notes"] = list(self.notes)
        return payload

    async def enqueue_audio(self, wav_bytes: bytes) -> None:
        # Drop oldest queued clip if Gemini falls far behind so live captions stay current.
        if self.audio_queue.full():
            try:
                _ = self.audio_queue.get_nowait()
                self.audio_queue.task_done()
            except asyncio.QueueEmpty:
                pass
        await self.audio_queue.put(wav_bytes)

    async def handle_recorder_status(
        self, state: str, message: str | None = None
    ) -> None:
        self.current_status = state
        self.last_error = message if state == "error" else None
        await self.ws_manager.broadcast(
            self.build_status_payload(status_override=state, message=message)
        )

    async def _process_queue(self) -> None:
        while True:
            wav_bytes = await self.audio_queue.get()
            try:
                if self.recorder.is_paused:
                    continue

                self.current_status = "processing"
                await self.ws_manager.broadcast(
                    self.build_status_payload(status_override="processing")
                )

                result = await self.assistant.process_audio(wav_bytes)

                if "error" in result:
                    err_msg = str(result["error"])
                    self.current_status = "error"
                    self.last_error = err_msg
                    await self.ws_manager.broadcast(
                        self.build_status_payload(
                            status_override="error", message=err_msg
                        )
                    )
                    continue

                en_transcript = str(result.get("en_transcript", "")).strip()
                if en_transcript:
                    turn_time = datetime.now().strftime("%H:%M:%S")
                    await self.ws_manager.broadcast(
                        {
                            "type": "result",
                            "en_transcript": en_transcript,
                            "id_translation": result.get("id_translation", ""),
                            "replies": result.get("replies", []),
                            "timestamp": turn_time,
                        }
                    )
                    note_data = result.get("notes") or {}
                    if (
                        isinstance(note_data, dict)
                        and str(note_data.get("category", "None")).lower() != "none"
                        and (note_data.get("title") or note_data.get("points"))
                    ):
                        saved_note = self.add_note(
                            category=str(note_data.get("category", "Key Point")),
                            title=str(note_data.get("title", "")),
                            points=list(note_data.get("points", [])),
                            transcript=en_transcript,
                            timestamp=turn_time,
                        )
                        await self.ws_manager.broadcast(
                            {"type": "note_added", "note": saved_note}
                        )

                next_state = "paused" if self.recorder.is_paused else "listening"
                self.current_status = next_state
                self.last_error = None
                await self.ws_manager.broadcast(
                    self.build_status_payload(status_override=next_state)
                )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                err_msg = f"Gagal memproses audio: {exc}"
                self.current_status = "error"
                self.last_error = err_msg
                await self.ws_manager.broadcast(
                    self.build_status_payload(status_override="error", message=err_msg)
                )
            finally:
                self.audio_queue.task_done()

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._process_queue())
        self.recorder.start()

    async def stop(self) -> None:
        await self.recorder.stop()
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None


coordinator = AppCoordinator()


@asynccontextmanager
async def lifespan(_: FastAPI):
    coordinator.start()
    try:
        yield
    finally:
        await coordinator.stop()


app = FastAPI(
    title="Meet Assistant",
    lifespan=lifespan,
)


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(
        INDEX_HTML_PATH,
        media_type="text/html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/health")
async def health_check() -> JSONResponse:
    return JSONResponse(
        {
            "ok": True,
            "status": coordinator.current_status,
            "is_paused": coordinator.recorder.is_paused,
            "threshold": coordinator.recorder.silence_threshold,
            "context": coordinator.assistant.meeting_context,
            "device": coordinator.recorder.device_name,
            "opacity": coordinator.window_controller.opacity,
            "capture_protected": coordinator.window_controller.capture_protected,
            "protection_active": coordinator.window_controller.protection_active,
            "history_turns": len(coordinator.assistant.history),
            "notes_count": len(coordinator.notes),
        }
    )


@app.get("/notes/export")
async def export_notes() -> Response:
    markdown = coordinator.export_notes_markdown()
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="notulen-meeting.md"',
            "Cache-Control": "no-cache",
        },
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await coordinator.ws_manager.connect(websocket)
    await websocket.send_json(
        coordinator.build_status_payload(
            msg_type="state",
            message=coordinator.last_error,
        )
    )

    try:
        while True:
            raw_msg = await websocket.receive_text()
            try:
                payload = json.loads(raw_msg)
            except json.JSONDecodeError:
                await websocket.send_json(
                    coordinator.build_status_payload(
                        status_override="error",
                        message="Format perintah WebSocket tidak valid.",
                    )
                )
                continue

            if not isinstance(payload, dict):
                continue

            action = payload.get("action")

            if action == "toggle_pause":
                is_paused = coordinator.recorder.toggle_pause()
                next_state = "paused" if is_paused else "listening"
                coordinator.current_status = next_state
                if not is_paused:
                    coordinator.last_error = None
                await coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(
                        status_override=next_state,
                        message=None,
                    )
                )

            elif action == "set_context":
                context_val = str(payload.get("context", ""))
                coordinator.assistant.set_context(context_val)
                await coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(
                        message=coordinator.last_error,
                    )
                )

            elif action == "set_threshold":
                try:
                    raw_val = int(payload.get("value", 400))
                except (TypeError, ValueError):
                    raw_val = coordinator.recorder.silence_threshold
                coordinator.recorder.set_threshold(raw_val)
                await coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(
                        message=coordinator.last_error,
                    )
                )

            elif action == "clear_history":
                coordinator.assistant.clear_history()
                await coordinator.ws_manager.broadcast({"type": "history_cleared"})

            elif action == "set_opacity":
                try:
                    raw_opacity = int(payload.get("value", 85))
                except (TypeError, ValueError):
                    raw_opacity = coordinator.window_controller.opacity
                coordinator.window_controller.set_opacity(raw_opacity)
                await coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(
                        message=coordinator.last_error,
                    )
                )

            elif action == "toggle_capture_protection":
                coordinator.window_controller.toggle_capture_protection()
                await coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(
                        message=coordinator.last_error,
                    )
                )

            elif action == "add_note":
                category = str(payload.get("category", "Key Point"))
                title = str(payload.get("title", "")).strip()
                raw_points = payload.get("points", [])
                points = (
                    [str(p).strip() for p in raw_points if str(p).strip()]
                    if isinstance(raw_points, list)
                    else []
                )
                if title or points:
                    saved_note = coordinator.add_note(
                        category=category,
                        title=title or category,
                        points=points,
                    )
                    await coordinator.ws_manager.broadcast(
                        {"type": "note_added", "note": saved_note}
                    )

            elif action == "delete_note":
                try:
                    note_id = int(payload.get("id", 0))
                except (TypeError, ValueError):
                    note_id = 0
                if note_id and coordinator.delete_note(note_id):
                    await coordinator.ws_manager.broadcast(
                        {"type": "note_deleted", "id": note_id}
                    )

            elif action == "clear_notes":
                coordinator.clear_notes()
                await coordinator.ws_manager.broadcast({"type": "notes_cleared"})

    except WebSocketDisconnect:
        coordinator.ws_manager.disconnect(websocket)
    except Exception:
        coordinator.ws_manager.disconnect(websocket)


def _run_desktop_overlay(host: str, port: int) -> None:
    import sys
    import threading
    import time
    import urllib.request
    import webview

    # pythonw.exe sets stdout/stderr to None, which causes uvicorn's formatter to fail on isatty().
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    config = uvicorn.Config(app, host=host, port=port, log_level="info")
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    health_url = f"http://{host}:{port}/health"
    for _ in range(50):
        try:
            with urllib.request.urlopen(health_url, timeout=0.5) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.1)

    window = webview.create_window(
        OVERLAY_TITLE,
        url=f"http://{host}:{port}/",
        width=420,
        height=740,
        min_size=(340, 480),
        on_top=True,
        background_color="#0F172A",
    )

    def on_shown() -> None:
        coordinator.window_controller.attach_by_title(OVERLAY_TITLE)
        if coordinator._loop is not None and coordinator._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                coordinator.ws_manager.broadcast(
                    coordinator.build_status_payload(message=coordinator.last_error)
                ),
                coordinator._loop,
            )

    window.events.shown += on_shown

    try:
        webview.start(gui="edgechromium")
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)
        sys.exit(0)


if __name__ == "__main__":
    import sys

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    server_only = "--server-only" in sys.argv or os.getenv("HEADLESS") == "1"
    if server_only:
        uvicorn.run("backend.main:app", host=host, port=port, reload=False)
    else:
        _run_desktop_overlay(host, port)
