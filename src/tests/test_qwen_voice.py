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

    def test_outage_cooldown_and_recovery(self):
        audio = fixture_wav()
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "qwen",
                                     "STREAMPULSE_QWEN_FALLBACK": "1"}), \
             patch.object(tts_engine, "monotonic", side_effect=[100, 110, 130]), \
             patch.object(qwen_voice, "synthesize", side_effect=[RuntimeError("offline"), audio, audio]) as synth, \
             patch.object(qwen_voice, "play_wav") as play, \
             patch.object(tts_engine.pyttsx3, "init") as init:
            for text in ("First failure", "During cooldown", "Recovered", "Next story", None):
                tts_engine.tts_queue.put(text)
            tts_engine.process_tts_queue()
            self.assertEqual([call.args[0] for call in synth.call_args_list],
                             ["First failure", "Recovered", "Next story"])
            self.assertEqual([call.args[0] for call in init.return_value.say.call_args_list],
                             ["First failure", "During cooldown"])
            self.assertEqual(play.call_count, 2)
            self.assertFalse(tts_engine.tts_is_speaking())

    def test_outage_mute_respects_cooldown(self):
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "qwen",
                                     "STREAMPULSE_QWEN_FALLBACK": "0"}), \
             patch.object(tts_engine, "monotonic", side_effect=[100, 110]), \
             patch.object(qwen_voice, "synthesize", side_effect=RuntimeError("offline")) as synth, \
             patch.object(qwen_voice, "play_wav") as play, \
             patch.object(tts_engine.pyttsx3, "init") as init:
            for text in ("First failure", "During cooldown", None):
                tts_engine.tts_queue.put(text)
            tts_engine.process_tts_queue()
            synth.assert_called_once_with("First failure")
            play.assert_not_called()
            init.assert_not_called()
            self.assertFalse(tts_engine.tts_is_speaking())

    def test_system_init_failure_recovers_after_cooldown(self):
        engine = MagicMock()
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "system"}), \
             patch.object(tts_engine, "monotonic", side_effect=[100, 110, 130]), \
             patch.object(tts_engine.pyttsx3, "init", side_effect=[RuntimeError("device offline"), engine]) as init:
            for text in ("Initial failure", "During cooldown", "Recovered", "Next story", None):
                tts_engine.tts_queue.put(text)
            tts_engine.process_tts_queue()
            self.assertEqual(init.call_count, 2)
            self.assertEqual([call.args[0] for call in engine.say.call_args_list],
                             ["Recovered", "Next story"])
            self.assertEqual(engine.runAndWait.call_count, 2)
            engine.stop.assert_called_once()
            self.assertFalse(tts_engine.tts_is_speaking())

    def test_system_playback_failure_releases_engine_without_replay(self):
        broken, recovered = MagicMock(), MagicMock()
        broken.runAndWait.side_effect = RuntimeError("device lost")
        broken.stop.side_effect = RuntimeError("cleanup failed")
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "system"}), \
             patch.object(tts_engine, "monotonic", side_effect=[100, 110, 130]), \
             patch.object(tts_engine.pyttsx3, "init", side_effect=[broken, recovered]) as init:
            for text in ("Partial playback", "During cooldown", "Recovered", None):
                tts_engine.tts_queue.put(text)
            tts_engine.process_tts_queue()
            self.assertEqual(init.call_count, 2)
            broken.say.assert_called_once_with("Partial playback")
            broken.stop.assert_called_once()
            recovered.say.assert_called_once_with("Recovered")
            recovered.stop.assert_called_once()
            self.assertFalse(tts_engine.tts_is_speaking())

    def test_playback_error_never_repeats_utterance(self):
        with patch.dict(os.environ, {"STREAMPULSE_TTS_BACKEND": "qwen",
                                     "STREAMPULSE_QWEN_FALLBACK": "1"}), \
             patch.object(qwen_voice, "synthesize", return_value=fixture_wav()) as synth, \
             patch.object(qwen_voice, "play_wav", side_effect=[RuntimeError("device error"), None]) as play, \
             patch.object(tts_engine.pyttsx3, "init") as init:
            for text in ("Playback failed", "Next story", None):
                tts_engine.tts_queue.put(text)
            tts_engine.process_tts_queue()
            self.assertEqual(synth.call_count, 2)
            self.assertEqual(play.call_count, 2)
            init.assert_not_called()
            self.assertFalse(tts_engine.tts_is_speaking())
