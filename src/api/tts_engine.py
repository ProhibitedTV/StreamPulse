"""Bounded, lazy text-to-speech worker; no audio initialization at import."""
import logging
import os
import queue
import threading
from time import monotonic

import pyttsx3
from api import qwen_voice

tts_queue = queue.Queue(maxsize=8)
_lock = threading.Lock()
_worker = None
_stopping = False
QWEN_RETRY_SECONDS = 30


def tts_is_speaking():
    """Treat queued and active speech as busy to avoid narration overlap."""
    return tts_queue.unfinished_tasks > 0


def process_tts_queue():
    backend = os.getenv("STREAMPULSE_TTS_BACKEND", "system").lower()
    engine = None
    attempted_system = False
    qwen_retry_at = None

    def speak_system(text):
        nonlocal engine, attempted_system
        if not attempted_system:
            attempted_system = True
            try:
                engine = pyttsx3.init()
            except Exception:
                logging.exception("System speech unavailable")
        if engine is not None:
            engine.say(text)
            engine.runAndWait()

    try:
        while True:
            text = tts_queue.get()
            try:
                if text is None:
                    return
                if backend == "off":
                    continue
                if backend == "qwen":
                    fallback = os.getenv("STREAMPULSE_QWEN_FALLBACK", "1") == "1"
                    if qwen_retry_at is not None and monotonic() < qwen_retry_at:
                        # Do not block each new story on a known unavailable service.
                        if fallback:
                            speak_system(text)
                        continue
                    try:
                        audio = qwen_voice.synthesize(text)
                    except Exception:
                        qwen_retry_at = monotonic() + QWEN_RETRY_SECONDS
                        logging.exception("Qwen synthesis unavailable; retry after %s seconds",
                                          QWEN_RETRY_SECONDS)
                        if fallback:
                            speak_system(text)
                    else:
                        if qwen_retry_at is not None:
                            logging.info("Qwen synthesis recovered")
                        qwen_retry_at = None
                        # Do not retry via another backend after a playback failure.
                        qwen_voice.play_wav(audio)
                else:
                    speak_system(text)
            except Exception:
                logging.exception("Speech playback failed")
            finally:
                tts_queue.task_done()
    finally:
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                logging.exception("TTS cleanup failed")


def _start_locked():
    global _worker, _stopping
    if _worker is None or not _worker.is_alive():
        _stopping = False
        _worker = threading.Thread(target=process_tts_queue, name="streampulse-tts", daemon=True)
        _worker.start()


def start_tts_thread():
    with _lock:
        _start_locked()


async def add_to_tts_queue(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("TTS request text cannot be empty.")
    with _lock:
        _start_locked()
        if _stopping:
            return False
        try:
            tts_queue.put_nowait(text)
            return True
        except queue.Full:
            logging.warning("TTS queue full; dropping narration")
            return False


def stop_tts_thread():
    global _stopping
    with _lock:
        if _worker is None or not _worker.is_alive() or _stopping:
            return
        _stopping = True
        # Drop pending speech on exit, but let the current utterance finish.
        while True:
            try:
                tts_queue.get_nowait()
                tts_queue.task_done()
            except queue.Empty:
                break
        tts_queue.put_nowait(None)


def shutdown_tts():
    stop_tts_thread()
