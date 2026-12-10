import os
import tempfile
import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication
from api import fetchers
from ui.stock_ticker import create_stock_ticker_widget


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

    def test_stock_ticker_instantiates(self):
        widget = create_stock_ticker_widget({"AAPL": "123.45"})
        self.assertIsNotNone(widget)
        widget.close()


if __name__ == "__main__":
    unittest.main()
