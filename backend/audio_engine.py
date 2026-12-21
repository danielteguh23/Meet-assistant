import asyncio
from collections import deque
import io
import time
from typing import Awaitable, Callable
import wave

import numpy as np
import pyaudiowpatch as pyaudio

SILENCE_DURATION = 1.2
MIN_AUDIO_DURATION = 1.0
MAX_AUDIO_DURATION = 30.0
CHUNK_SIZE = 2048
SAMPLE_WIDTH_BYTES = 2  # 16-bit PCM (paInt16)


class WindowsLoopbackRecorder:
    def __init__(
        self,
        on_audio_ready: Callable[[bytes], Awaitable[None]],
        on_status: Callable[[str, str | None], Awaitable[None]] | None = None,
    ) -> None:
        self.on_audio_ready = on_audio_ready
        self.on_status = on_status
        self.is_paused: bool = False
        self.silence_threshold: int = 400
        self.device_name: str = ""
        self._running: bool = False
        self._task: asyncio.Task[None] | None = None

    def toggle_pause(self) -> bool:
        self.is_paused = not self.is_paused
        return self.is_paused

    def set_threshold(self, value: int) -> int:
        self.silence_threshold = max(50, min(5000, int(value)))
        return self.silence_threshold

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._running = True
            self._task = asyncio.create_task(self.run())

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _emit_status(self, state: str, message: str | None = None) -> None:
        if self.on_status is not None:
            await self.on_status(state, message)

    @staticmethod
    def _find_loopback_device(pa: pyaudio.PyAudio) -> dict:
        wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_output = pa.get_device_info_by_index(wasapi_info["defaultOutputDevice"])

        if default_output.get("isLoopbackDevice", False):
            return default_output

        for loopback in pa.get_loopback_device_info_generator():
            if default_output["name"] in loopback["name"]:
                return loopback

        for idx in range(pa.get_device_count()):
            dev = pa.get_device_info_by_index(idx)
            if dev.get("isLoopbackDevice", False):
                return dev

        raise RuntimeError("Perangkat WASAPI Loopback tidak ditemukan di Windows.")

    @staticmethod
    def _pcm_to_wav_bytes(pcm_bytes: bytes, channels: int, sample_rate: int) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(SAMPLE_WIDTH_BYTES)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        return buffer.getvalue()

    async def run(self) -> None:
        while self._running:
            pa: pyaudio.PyAudio | None = None
            stream: pyaudio.Stream | None = None

            try:
                pa = pyaudio.PyAudio()
                loopback_dev = self._find_loopback_device(pa)
                self.device_name = str(loopback_dev.get("name", "WASAPI Loopback"))
                channels = max(1, int(loopback_dev.get("maxInputChannels", 2)))
                sample_rate = int(loopback_dev.get("defaultSampleRate", 48000))
                chunk_seconds = CHUNK_SIZE / float(sample_rate)
                tail_chunks = max(1, int(0.25 / chunk_seconds))

                stream = pa.open(
                    format=pyaudio.paInt16,
                    channels=channels,
                    rate=sample_rate,
                    input=True,
                    frames_per_buffer=CHUNK_SIZE,
                    input_device_index=int(loopback_dev["index"]),
                )

                await self._emit_status(
                    "paused" if self.is_paused else "listening", None
                )

                pre_roll: deque[bytes] = deque(maxlen=max(2, int(0.2 / chunk_seconds)))
                recorded_chunks: list[bytes] = []
                is_recording = False
                first_voice_idx = 0
                last_voice_idx = 0
                last_voice_time = 0.0

                while self._running:
                    # Avoid blocking a worker thread indefinitely when Windows WASAPI has no active output stream.
                    available = await asyncio.to_thread(stream.get_read_available)

                    if available < CHUNK_SIZE:
                        if self.is_paused:
                            is_recording = False
                            recorded_chunks.clear()
                            pre_roll.clear()
                        elif is_recording and (
                            time.monotonic() - last_voice_time
                        ) >= SILENCE_DURATION:
                            await self._finalize_utterance(
                                recorded_chunks=recorded_chunks,
                                first_voice_idx=first_voice_idx,
                                last_voice_idx=last_voice_idx,
                                tail_chunks=tail_chunks,
                                chunk_seconds=chunk_seconds,
                                channels=channels,
                                sample_rate=sample_rate,
                            )
                            is_recording = False
                            recorded_chunks.clear()
                            pre_roll.clear()
                        await asyncio.sleep(0.025)
                        continue

                    pcm_chunk = await asyncio.to_thread(stream.read, CHUNK_SIZE, False)

                    if self.is_paused:
                        is_recording = False
                        recorded_chunks.clear()
                        pre_roll.clear()
                        continue

                    samples = np.frombuffer(pcm_chunk, dtype=np.int16)
                    amplitude = float(np.abs(samples).mean()) if samples.size else 0.0
                    now = time.monotonic()

                    if amplitude >= self.silence_threshold:
                        if not is_recording:
                            is_recording = True
                            recorded_chunks = list(pre_roll)
                            first_voice_idx = len(recorded_chunks)
                            pre_roll.clear()
                        recorded_chunks.append(pcm_chunk)
                        last_voice_idx = len(recorded_chunks) - 1
                        last_voice_time = now

                        active_seconds = (
                            last_voice_idx - first_voice_idx + 1
                        ) * chunk_seconds
                        if active_seconds >= MAX_AUDIO_DURATION:
                            await self._finalize_utterance(
                                recorded_chunks=recorded_chunks,
                                first_voice_idx=first_voice_idx,
                                last_voice_idx=last_voice_idx,
                                tail_chunks=tail_chunks,
                                chunk_seconds=chunk_seconds,
                                channels=channels,
                                sample_rate=sample_rate,
                            )
                            is_recording = False
                            recorded_chunks.clear()
                    else:
                        if is_recording:
                            recorded_chunks.append(pcm_chunk)
                            if (now - last_voice_time) >= SILENCE_DURATION:
                                await self._finalize_utterance(
                                    recorded_chunks=recorded_chunks,
                                    first_voice_idx=first_voice_idx,
                                    last_voice_idx=last_voice_idx,
                                    tail_chunks=tail_chunks,
                                    chunk_seconds=chunk_seconds,
                                    channels=channels,
                                    sample_rate=sample_rate,
                                )
                                is_recording = False
                                recorded_chunks.clear()
                        else:
                            pre_roll.append(pcm_chunk)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                await self._emit_status(
                    "error", f"Gangguan perangkat audio loopback: {exc}"
                )
                await asyncio.sleep(3.0)
            finally:
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
                if pa is not None:
                    try:
                        pa.terminate()
                    except Exception:
                        pass

    async def _finalize_utterance(
        self,
        recorded_chunks: list[bytes],
        first_voice_idx: int,
        last_voice_idx: int,
        tail_chunks: int,
        chunk_seconds: float,
        channels: int,
        sample_rate: int,
    ) -> None:
        utterance_duration = (last_voice_idx - first_voice_idx + 1) * chunk_seconds
        if utterance_duration < MIN_AUDIO_DURATION:
            return

        end_idx = min(len(recorded_chunks), last_voice_idx + 1 + tail_chunks)
        pcm_bytes = b"".join(recorded_chunks[:end_idx])
        wav_bytes = self._pcm_to_wav_bytes(pcm_bytes, channels, sample_rate)
        await self.on_audio_ready(wav_bytes)
