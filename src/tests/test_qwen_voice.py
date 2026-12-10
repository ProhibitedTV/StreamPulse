import asyncio
import io
import os
import threading
import unittest
import wave
from http.server import HTTPServer
from unittest.mock import MagicMock, patch

from api import qwen_voice, tts_engine
from api.qwen_service import handler_for


def fixture_wav():
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x00\x00" * 1600)
    return out.getvalue()


class QwenContractTests(unittest.TestCase):
    def test_invalid_audio(self):
        with self.assertRaises(Exception):
            qwen_voice.validate_wav(b"not a wave")
        with self.assertRaises(ValueError):
            qwen_voice.validate_wav(fixture_wav()[:-10])

    def test_loopback_service_and_auth(self):
        audio = fixture_wav()
        voice = MagicMock()
        voice.synthesize.return_value = audio
        secret = "test-secret-not-for-production"
        with HTTPServer(("127.0.0.1", 0), handler_for(voice, secret)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, {"STREAMPULSE_QWEN_PORT": str(server.server_port),
                                             "STREAMPULSE_QWEN_TOKEN": secret}):
                    self.assertEqual(qwen_voice.synthesize("Fixture news"), audio)
                    voice.synthesize.assert_called_once_with("Fixture news")
                    with patch.dict(os.environ, {"STREAMPULSE_QWEN_TOKEN": "wrong"}):
                        with self.assertRaises(RuntimeError):
                            qwen_voice.synthesize("Rejected")
                    self.assertEqual(voice.synthesize.call_count, 1)
            finally:
                server.shutdown()
                thread.join(5)

    def test_queue_falls_back_once(self):
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "qwen",
                                     "STREAMPULSE_QWEN_FALLBACK": "1"}), \
             patch.object(qwen_voice, "synthesize", side_effect=RuntimeError("offline")), \
             patch.object(tts_engine.pyttsx3, "init") as init:
            tts_engine.tts_queue.put("Fixture")
            tts_engine.tts_queue.put(None)
            tts_engine.process_tts_queue()
            init.return_value.say.assert_called_once_with("Fixture")
            init.return_value.runAndWait.assert_called_once()
            self.assertFalse(tts_engine.tts_is_speaking())

    def test_success_does_not_start_system_speech(self):
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "qwen"}), \
             patch.object(qwen_voice, "synthesize", return_value=fixture_wav()), \
             patch.object(qwen_voice, "play_wav") as play, \
             patch.object(tts_engine.pyttsx3, "init") as init:
            tts_engine.tts_queue.put("Fixture")
            tts_engine.tts_queue.put(None)
            tts_engine.process_tts_queue()
            play.assert_called_once()
            init.assert_not_called()
