import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from api import sentiment


def mock_http(payload=None, error=None):
    response = MagicMock()
    response.raise_for_status.side_effect = error
    async def chunks(_chunk_size):
        yield json.dumps(payload).encode("utf-8")

    response.content.iter_chunked.side_effect = chunks
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=response)
    context.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.get.return_value = context
    session.post.return_value = context
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=session)
    client.__aexit__ = AsyncMock(return_value=False)
    return client, session


class TestSentimentAnalysis(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sentiment.processed_story_ids.clear()
        sentiment._inflight.clear()
        self.root = MagicMock()
        self.label = MagicMock()

    def test_processed_history_is_bounded(self):
        history = sentiment.RecentStoryHistory(capacity=3)
        for index in range(100):
            history.add(("source", index))
            self.assertLessEqual(len(history), 3)
        self.assertNotIn(("source", 96), history)
        self.assertIn(("source", 97), history)
        history.add(("source", 97))
        history.add(("source", 100))
        self.assertNotIn(("source", 97), history)
        self.assertIn(("source", 100), history)
        history.clear()
        self.assertEqual(len(history), 0)
        with self.assertRaises(ValueError):
            sentiment.RecentStoryHistory(capacity=0)

    async def test_evicted_story_becomes_eligible_again(self):
        client, _ = mock_http({"response": "Neutral."})
        with patch.object(sentiment, "processed_story_ids", sentiment.RecentStoryHistory(2)), \
             patch.object(sentiment, "list_models", AsyncMock(return_value=["local"])), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client), \
             patch.object(sentiment, "update_ui"), \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            for story_id in ("a", "b", "c"):
                self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, story_id), "Neutral.")
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "c"), "already_processed")
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "a"), "Neutral.")
            self.assertEqual(speak.await_count, 4)
            self.assertEqual(len(sentiment.processed_story_ids), 2)

    async def test_oversized_analysis_is_retryable_and_silent(self):
        client, _ = mock_http({"response": "x" * (sentiment.MAX_ANALYSIS_CHARS + 1)})
        with patch.object(sentiment, "list_models", AsyncMock(return_value=["local"])), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client), \
             patch.object(sentiment, "update_ui"), \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "oversize"), "error")
            self.assertNotIn("oversize", sentiment.processed_story_ids)
            self.assertNotIn("oversize", sentiment._inflight)
            speak.assert_not_awaited()

    async def test_oversized_stream_is_rejected_before_completion(self):
        async def chunks():
            yield b'{"response":"1234","done":false}\n'
            yield b'{"response":"5678","done":false}\n'
            self.fail("Oversized stream should stop before reading another chunk")
        response = MagicMock()
        response.content = chunks()
        with patch.object(sentiment, "MAX_ANALYSIS_CHARS", 7):
            with self.assertRaisesRegex(ValueError, "analysis limit"):
                await sentiment._read_result(response, True)

    async def test_body_limit_stops_before_parsing_or_reading_more(self):
        response = MagicMock()

        async def chunks(_chunk_size):
            yield b"1234"
            yield b"5678"
            self.fail("Oversized response should stop reading")

        response.content.iter_chunked.side_effect = chunks
        with patch.object(sentiment, "MAX_OLLAMA_BODY_BYTES", 7), \
             patch.object(sentiment, "_json_object") as parse:
            with self.assertRaisesRegex(ValueError, "body limit"):
                await sentiment._read_result(response, False)
            parse.assert_not_called()

    async def test_metadata_only_stream_counts_towards_body_limit(self):
        response = MagicMock()

        async def chunks():
            yield b'{"response":"","done":false}\n'
            yield b'{"response":"","done":false}\n'
            self.fail("Oversized stream should stop reading")

        response.content = chunks()
        with patch.object(sentiment, "MAX_OLLAMA_BODY_BYTES", 40):
            with self.assertRaisesRegex(ValueError, "body limit"):
                await sentiment._read_result(response, True)

    async def test_exact_body_limit_accepts_valid_unicode_json(self):
        response = MagicMock()
        raw = json.dumps({"response": "caf\u00e9"}, ensure_ascii=False).encode("utf-8")

        async def chunks(_chunk_size):
            yield raw[:9]
            yield raw[9:]

        response.content.iter_chunked.side_effect = chunks
        with patch.object(sentiment, "MAX_OLLAMA_BODY_BYTES", len(raw)):
            self.assertEqual(await sentiment._read_result(response, False), "caf\u00e9")

    async def test_non_object_response_is_rejected(self):
        response = MagicMock()

        async def chunks(_chunk_size):
            yield b'["invalid"]'

        response.content.iter_chunked.side_effect = chunks
        with self.assertRaisesRegex(ValueError, "JSON object"):
            await sentiment._read_result(response, False)

    async def test_model_discovery_body_limit(self):
        client, _ = mock_http({"models": [], "extra": "x" * 100})
        with patch.object(sentiment, "MAX_OLLAMA_BODY_BYTES", 64), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client):
            self.assertEqual(await sentiment.list_models(), "error")

    async def test_body_limit_failure_is_retryable_and_silent(self):
        client, _ = mock_http({"response": "Neutral.", "extra": "x" * 100})
        with patch.object(sentiment, "MAX_OLLAMA_BODY_BYTES", 64), \
             patch.object(sentiment, "list_models", AsyncMock(return_value=["local"])), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client), \
             patch.object(sentiment, "update_ui"), \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "id"), "error")
            self.assertNotIn("id", sentiment.processed_story_ids)
            self.assertNotIn("id", sentiment._inflight)
            speak.assert_not_awaited()

    async def test_stream_requires_boolean_completion(self):
        response = MagicMock()

        async def chunks():
            yield b'{"response":"Partial","done":"false"}\n'

        response.content = chunks()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            await sentiment._read_result(response, True)

    async def test_list_models(self):
        client, session = mock_http({"models": [{"name": "local:latest"}, {}]})
        with patch.object(sentiment.aiohttp, "ClientSession", return_value=client) as factory:
            with patch.dict(sentiment.os.environ, {"OLLAMA_HOST": "http://example.test:11434/"}):
                self.assertEqual(await sentiment.list_models(), ["local:latest"])
        session.get.assert_called_once_with("http://example.test:11434/api/tags")
        self.assertEqual(factory.call_args.kwargs["timeout"].total, 5)

    async def test_model_discovery_timeout(self):
        client, _ = mock_http(error=asyncio.TimeoutError())
        with patch.object(sentiment.aiohttp, "ClientSession", return_value=client):
            self.assertEqual(await sentiment.list_models(), "error")

    async def test_analysis_fallback_and_single_narration(self):
        client, session = mock_http({"response": "Neutral. No clear bias."})
        with patch.object(sentiment, "list_models", AsyncMock(return_value=["local:latest"])), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client) as factory, \
             patch.object(sentiment, "update_ui") as ui, \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            first = await sentiment.analyze_text("News", self.root, self.label, "id", model="missing")
            second = await sentiment.analyze_text("News", self.root, self.label, "id")
        self.assertEqual(first, "Neutral. No clear bias.")
        self.assertEqual(second, "already_processed")
        speak.assert_awaited_once_with(first)
        ui.assert_called_once_with(self.root, self.label, "AI analysis: " + first)
        self.assertEqual(session.post.call_args.kwargs["json"]["model"], "local:latest")
        self.assertEqual(session.post.call_args.kwargs["json"]["options"]["num_predict"], 512)
        self.assertEqual(factory.call_args.kwargs["timeout"].total, 90)

    async def test_empty_result_is_retryable_and_silent(self):
        client, _ = mock_http({"response": " "})
        with patch.object(sentiment, "list_models", AsyncMock(return_value=["local"])), \
             patch.object(sentiment.aiohttp, "ClientSession", return_value=client), \
             patch.object(sentiment, "update_ui"), \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "id"), "error")
        self.assertNotIn("id", sentiment.processed_story_ids)
        self.assertNotIn("id", sentiment._inflight)
        speak.assert_not_awaited()

    async def test_no_models_is_silent(self):
        with patch.object(sentiment, "list_models", AsyncMock(return_value=[])), \
             patch.object(sentiment, "update_ui"), \
             patch.object(sentiment, "add_to_tts_queue", AsyncMock()) as speak:
            self.assertEqual(await sentiment.analyze_text("News", self.root, self.label, "id"), "error")
        speak.assert_not_awaited()

    async def test_streaming_result(self):
        async def chunks():
            yield b'{"response":"Hello ","done":false}\n'
            yield b'{"response":"world","done":true}\n'
        response = MagicMock()
        response.content = chunks()
        self.assertEqual(await sentiment._read_result(response, True), "Hello world")

    async def test_incomplete_stream_is_rejected(self):
        async def chunks():
            yield b'{"response":"Partial","done":false}\n'
        response = MagicMock()
        response.content = chunks()
        with self.assertRaises(ValueError):
            await sentiment._read_result(response, True)


if __name__ == "__main__":
    unittest.main()
