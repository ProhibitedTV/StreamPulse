import asyncio
import os
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from PyQt5.QtWidgets import QApplication, QWidget, QLabel
from ui import gui, story_display
from ui.stock_ticker import StockTicker, format_stock_data


class BroadcastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_source_and_dedup(self):
        entries = [{"title": "<b>A</b>", "link": "https://example.test/a", "summary": "<p>Summary</p>"},
                   {"title": "duplicate", "link": "https://example.test/a"}]
        result = story_display.collect_stories([{"url": "https://example.test/rss",
                  "feed": {"feed": {"title": "Example News"}, "entries": entries}}])
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]["title"], result[0]["description"], result[0]["source"]),
                         ("A", "Summary", "Example News"))

    def test_ticker_does_not_grow(self):
        ticker = StockTicker({})
        before = ticker.ticker_text
        for _ in range(100):
            ticker.scroll_ticker()
        self.assertEqual(ticker.ticker_text, before)
        self.assertIn("N/A", format_stock_data({"BAD": {"error": "unavailable"}}))
        ticker.close()

    def test_grid_rotation_and_capture(self):
        async def run():
            categories = ["General", "Financial", "Video Games", "Science & Tech", "Health & Environment", "Entertainment"]
            feeds = {category: [{"url": "https://example.test/rss",
                     "feed": {"feed": {"title": "Fixture News"}, "entries": [
                        {"title": f"{category}: sample headline {i+1}", "id": f"{category}-{i}",
                         "description": "Illustrative fixture text for an offline rendering test. Not real news.",
                         "published": "Fixture date"} for i in range(2)]}}] for category in categories}
            with patch.object(gui, "create_global_stats_widget", side_effect=lambda: QLabel("Global statistics / fixture")), \
                 patch.object(gui, "create_world_clock_widget", side_effect=lambda: QLabel("World clock / fixture")), \
                 patch.object(gui.MainWindow, "start_right_rotation"), \
                 patch.object(story_display, "fetch_image_for_story", AsyncMock(return_value=None)):
                window = gui.MainWindow(feeds, {"AAPL": "123.45", "BAD": None})
                await asyncio.gather(*list(window._tasks))
                window.show()
                self.app.processEvents()
                self.assertEqual(window.news_grid_layout.count(), 6)
                old, stories, progress = window.story_widgets["General"]
                window.progress_timers["General"].timeout.emit()
                self.assertIsInstance(progress.value(), int)
                await window.update_story_card("General", old, stories, progress)
                new, _, _ = window.story_widgets["General"]
                self.assertIsNot(old, new)
                self.assertEqual(window.news_grid_layout.count(), 6)
                self.assertEqual(window.current_story_index["General"], 1)
                self.assertIn("Fixture News", new.findChild(QLabel, "storySource").text())
                self.app.processEvents()
                if os.getenv("STREAMPULSE_CAPTURE"):
                    path = Path(os.environ["STREAMPULSE_CAPTURE"])
                    path.parent.mkdir(parents=True, exist_ok=True)
                    self.assertTrue(window.grab().save(str(path)))
                window.close()
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
