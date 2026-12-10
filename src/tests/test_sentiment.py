import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from api import sentiment


def mock_http(payload=None, error=None):
    response = MagicMock()
    response.raise_for_status.side_effect = error
    response.json = AsyncMock(return_value=payload)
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
