import os
import asyncio
import io
from pathlib import Path
from PIL import Image
from unittest.mock import AsyncMock, MagicMock
import tempfile
import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication
from api import fetchers
from ui.stock_ticker import create_stock_ticker_widget
from ui.loading_screen import RSSFeedLoader, StockDataLoader


class RuntimeSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_default_image_from_other_working_directory(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            try:
                os.chdir(directory)
                self.assertTrue(os.path.isfile(fetchers.DEFAULT_IMAGE_PATH))
                pixmap = fetchers.load_default_image(100, 50)
                self.assertIsNotNone(pixmap)
                self.assertFalse(pixmap.isNull())
                self.assertEqual((pixmap.width(), pixmap.height()), (100, 50))
            finally:
                os.chdir(previous)

    def test_cache_creation_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(fetchers, "CACHE_DIR", os.path.join(directory, "images")):
                first = fetchers.cache_image_path("https://example.test/image.png")
                self.assertEqual(first, fetchers.cache_image_path("https://example.test/image.png"))
                self.assertTrue(os.path.isdir(os.path.dirname(first)))

    def test_cache_eviction_preserves_recent_and_unrelated_files(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(fetchers, "CACHE_DIR", directory), \
             patch.object(fetchers, "MAX_CACHE_ENTRIES", 2), \
             patch.object(fetchers, "MAX_CACHE_BYTES", 8):
            paths = [Path(fetchers.cache_image_path(str(i), 10, 10)) for i in range(3)]
            for index, path in enumerate(paths):
                path.write_bytes(b"12345")
                os.utime(path, (100 + index, 100 + index))
            unrelated = Path(directory) / "keep.png"
            unrelated.write_bytes(b"not managed")
            fetchers.prune_image_cache()
            self.assertFalse(paths[0].exists())
            self.assertFalse(paths[1].exists())
            self.assertTrue(paths[2].exists())
            self.assertTrue(unrelated.exists())

    def test_cache_entry_limit_independent_of_byte_limit(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(fetchers, "CACHE_DIR", directory), \
             patch.object(fetchers, "MAX_CACHE_ENTRIES", 1):
            first = Path(fetchers.cache_image_path("same", 10, 10))
            second = Path(fetchers.cache_image_path("same", 20, 20))
            self.assertNotEqual(first, second)
            first.write_bytes(b"1")
            second.write_bytes(b"2")
            os.utime(first, (100, 100))
            os.utime(second, (200, 200))
            fetchers.prune_image_cache()
            self.assertFalse(first.exists())
            self.assertTrue(second.exists())

    def test_image_download_enforces_actual_size(self):
        async def chunks(_):
            yield b"123"
            yield b"456"
        response = MagicMock()
        response.headers = {"Content-Length": "2"}
        response.content.iter_chunked = chunks
        with self.assertRaisesRegex(ValueError, "download limit"):
            asyncio.run(fetchers.read_image_body(response, 5))
        response.headers = {}
        with self.assertRaises(ValueError):
            asyncio.run(fetchers.read_image_body(response, 5))
        self.assertEqual(asyncio.run(fetchers.read_image_body(response, 6)), b"123456")

    def test_image_pixel_limit_before_resize(self):
        buffer = io.BytesIO()
        Image.new("RGB", (11, 10)).save(buffer, format="PNG")
        with patch.object(fetchers, "MAX_IMAGE_PIXELS", 100):
            with self.assertRaisesRegex(ValueError, "pixel limit"):
                fetchers.resized_image_bytes(buffer.getvalue(), 2, 2)
        result = fetchers.resized_image_bytes(buffer.getvalue(), 2, 2)
        with Image.open(io.BytesIO(result)) as image:
            self.assertEqual(image.size, (2, 2))

    def test_failed_cache_write_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(fetchers, "CACHE_DIR", directory), \
             patch.object(fetchers.os, "replace", side_effect=PermissionError("read only")):
            path = fetchers.cache_image_path("fixture", 10, 10)
            fetchers.save_cached_image(path, b"fixture")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_rss_startup_failure_still_signals_completion(self):
        loader = RSSFeedLoader()
        results = []
        loader.data_loaded_signal.connect(results.append)
        with patch.object(fetchers, "initialize_feeds", AsyncMock(side_effect=RuntimeError("offline"))):
            loader.run()
        self.assertEqual(results, [{}])

    def test_rss_startup_invalid_result_signals_empty_data(self):
        loader = RSSFeedLoader()
        results = []
        loader.data_loaded_signal.connect(results.append)
        with patch.object(fetchers, "initialize_feeds", AsyncMock(return_value=None)):
            loader.run()
        self.assertEqual(results, [{}])

    def test_stock_startup_uses_bounded_batch_and_normalizes_missing_quotes(self):
        loader = StockDataLoader()
        results = []
        loader.stock_data_signal.connect(results.append)
        with patch.object(fetchers, "STOCKS", ["A", "B", "C", "D"]), \
             patch.object(fetchers, "refresh_stock_quotes", AsyncMock(return_value={
                 "A": "123.45", "B": {"error": "offline"}, "C": "nan", "EXTRA": "999"
             })) as refresh:
            loader.run()
        refresh.assert_awaited_once_with(["A", "B", "C", "D"])
        self.assertEqual(results, [{"A": "123.45", "B": None, "C": None, "D": None}])

    def test_stock_startup_failure_preserves_unavailable_symbols(self):
        loader = StockDataLoader()
        results = []
        loader.stock_data_signal.connect(results.append)
        with patch.object(fetchers, "STOCKS", ["A", "B"]), \
             patch.object(fetchers, "refresh_stock_quotes", AsyncMock(side_effect=RuntimeError("offline"))):
            loader.run()
        self.assertEqual(results, [{"A": None, "B": None}])

    def test_stock_ticker_instantiates(self):
        widget = create_stock_ticker_widget({"AAPL": "123.45"})
        self.assertIsNotNone(widget)
        widget.close()


if __name__ == "__main__":
    unittest.main()
