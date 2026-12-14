import asyncio
import os
import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from ui.lower_third import LowerThird, headline_status
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace
from PyQt5.QtWidgets import QApplication, QWidget, QLabel
from ui import gui, story_display
from api.broadcast_health import BroadcastHealth
from ui.stock_ticker import StockTicker, format_stock_data


class BroadcastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_headline_status_and_attribution(self):
        now = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
        story = {"title": "<b>Fixture headline</b>", "source": "Fixture publisher",
                 "published": "2026-12-10T19:45:00Z"}
        self.assertEqual(headline_status(story, now), "RECENTLY PUBLISHED")
        self.assertEqual(headline_status(dict(story, retained=True), now), "RETAINED FEED")
        self.assertEqual(headline_status(dict(story, published="2026-12-10T21:00:00Z"), now),
                         "FEATURED HEADLINE")
        self.assertEqual(headline_status(dict(story, published="2026-12-10T19:45:00"), now),
                         "FEATURED HEADLINE")
        bar = LowerThird(animate=False)
        bar.resize(1800, 86)
        bar.set_story(story, "General", now)
        self.assertEqual(bar.status.text(), "RECENTLY PUBLISHED")
        self.assertIn("Fixture publisher", bar.metadata.toolTip())
        self.assertEqual(bar.headline.toolTip(), "Fixture headline")
        bar.set_story(None)
        self.assertEqual(bar.status.text(), "NEWS DESK")
        bar.close()

    def test_pinned_headline_freshness_expires_without_rotation(self):
        story = {"title": "Pinned fixture", "source": "Fixture publisher",
                 "published": "2026-12-10T19:00:00Z"}
        boundary = datetime(2026, 12, 10, 20, 0, tzinfo=timezone.utc)
        expired = datetime(2026, 12, 10, 20, 0, 1, tzinfo=timezone.utc)
        bar = LowerThird(animate=False)
        try:
            bar.set_story(story, "General", boundary)
            self.assertEqual(bar.status.text(), "RECENTLY PUBLISHED")
            with patch("ui.lower_third.datetime", wraps=datetime) as clock:
                clock.now.return_value = expired
                self.assertTrue(bar._freshness_timer.isActive())
                bar._freshness_timer.timeout.emit()
                self.assertEqual(bar.status.text(), "FEATURED HEADLINE")
                self.assertEqual(bar.headline.toolTip(), "Pinned fixture")
                self.assertIn("Fixture publisher", bar.metadata.toolTip())
                bar.set_story(dict(story, retained=True), "General")
                bar._freshness_timer.timeout.emit()
                self.assertEqual(bar.status.text(), "RETAINED FEED")
                bar.set_story(None)
                bar._freshness_timer.timeout.emit()
                self.assertEqual(bar.status.text(), "NEWS DESK")
        finally:
            bar.close()

    def test_source_and_dedup(self):
        entries = [{"title": "<b>A</b>", "link": "https://example.test/a", "summary": "<p>Summary</p>"},
                   {"title": "duplicate", "link": "https://example.test/a"}]
        result = story_display.collect_stories([{"url": "https://example.test/rss",
                  "feed": {"feed": {"title": "Example News"}, "entries": entries}}])
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]["title"], result[0]["description"], result[0]["source"]),
                         ("A", "Summary", "Example News"))

    def test_sources_interleave_and_remain_bounded(self):
        feeds = []
        for source in ("Alpha", "Beta", "Gamma"):
            feeds.append({"url": "https://example.test/" + source,
                          "retained": source == "Beta",
                          "feed": {"feed": {"title": source}, "entries": [
                              {"id": f"{source}-{i}", "title": f"{source} story {i}"}
                              for i in range(40)]}})
        feeds[1]["feed"]["entries"].insert(0, {"id": "Alpha-0", "title": "Duplicate"})
        stories = story_display.collect_stories(feeds)
        self.assertEqual(len(stories), 3 * story_display.MAX_STORIES_PER_FEED)
        self.assertEqual([item["source"] for item in stories[:6]],
                         ["Alpha", "Beta", "Gamma", "Alpha", "Beta", "Gamma"])
        self.assertTrue(stories[1]["retained"])
        self.assertEqual(len({item["id"] for item in stories}), len(stories))
        self.assertNotIn("Duplicate", [item["title"] for item in stories])

    def test_feed_catalog_keeps_six_categories_and_unique_http_urls(self):
        from urllib.parse import urlsplit
        config = json.loads((Path(gui.__file__).parent / "rss_feeds.json").read_text(encoding="utf-8"))
        self.assertEqual(list(config), ["General", "Financial", "Video Games",
                                        "Science & Tech", "Health & Environment", "Entertainment"])
        urls = [url for feeds in config.values() for url in feeds]
        self.assertGreaterEqual(len(urls), 82)
        self.assertEqual(len(urls), len(set(urls)))
        self.assertTrue(all(urlsplit(url).scheme in ("https", "http") and
                            urlsplit(url).hostname for url in urls))

    def test_ticker_does_not_grow(self):
        ticker = StockTicker({})
        before = ticker.ticker_text
        for _ in range(100):
            ticker.scroll_ticker()
        self.assertEqual(ticker.ticker_text, before)
        self.assertIn("N/A", format_stock_data({"BAD": {"error": "unavailable"}}))
        ticker.close()

    def test_ai_outage_backs_off_and_success_restores_normal_rotation(self):
        async def run():
            scheduled = []
            window = SimpleNamespace(
                _closing=False, _analysis_backoff=gui.AnalysisBackoff(),
                _schedule=scheduled.append, start_right_rotation=MagicMock(),
                sentiment_label=MagicMock(),
                get_current_sentiment_analysis=AsyncMock(side_effect=[
                    ("A", "error"), ("B", "error"), ("C", "error"),
                    ("D", "error"), ("E", "error"), ("F", "error"),
                    ("G", "error"), (None, None), ("H", "already_processed"),
                    ("I", "Recovered."), ("J", "error"),
                    RuntimeError("temporary failure"),
                ]),
            )
            with patch.object(gui, "tts_is_speaking", return_value=False), \
                 patch.object(gui.QTimer, "singleShot") as timer:
                for expected in (15000, 30000, 60000, 120000, 240000,
                                 300000, 300000, 1000, 1000, 1000, 15000, 30000):
                    gui.MainWindow.start_right_rotation(window)
                    await scheduled.pop()
                    timer.assert_called_with(expected, window.start_right_rotation)
                window.sentiment_label.setPlainText.assert_called_once_with(
                    "Story: I\n\nAI analysis: Recovered.")
                self.assertEqual(window.get_current_sentiment_analysis.await_count, 12)

        asyncio.run(run())

    def test_ai_rotation_does_not_probe_while_speaking_or_after_close(self):
        async def run():
            scheduled = []
            window = SimpleNamespace(
                _closing=False, _analysis_backoff=gui.AnalysisBackoff(),
                _schedule=scheduled.append, start_right_rotation=MagicMock(),
                get_current_sentiment_analysis=AsyncMock(),
            )
            with patch.object(gui, "tts_is_speaking", return_value=True), \
                 patch.object(gui.QTimer, "singleShot") as timer:
                gui.MainWindow.start_right_rotation(window)
                await scheduled.pop()
                timer.assert_called_once_with(1000, window.start_right_rotation)
                window._closing = True
                gui.MainWindow.start_right_rotation(window)
                self.assertEqual(scheduled, [])
                window.get_current_sentiment_analysis.assert_not_awaited()

        asyncio.run(run())

    def test_health_atomic_snapshot_and_write_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "health.json"
            monitor = BroadcastHealth(path)
            fields = dict(rss=(2, 1, 3), quotes=(4, 2), cards=2,
                          ai_active=False, speech_busy=True, auto_refresh=True)
            self.assertTrue(monitor.publish(**fields))
            initial = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(initial["rss"], {"received": 2, "retained": 1, "unavailable": 3})
            self.assertEqual(initial["market"], {"available": 4, "unavailable": 2})
            self.assertEqual(initial["state"], "running")
            self.assertIsNone(initial["news_refresh_completed_utc"])
            with patch("api.broadcast_health.os.replace", side_effect=PermissionError("busy")):
                self.assertFalse(monitor.publish(**fields))
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), initial)
                self.assertEqual(list(Path(directory).iterdir()), [path])
            monitor.news_completed_at = "fixture-time"
            self.assertTrue(monitor.publish(**fields, state="stopped"))
            final = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(final["sequence"], 3)
            self.assertEqual(final["state"], "stopped")
            self.assertEqual(final["news_refresh_completed_utc"], "fixture-time")

    def test_health_timer_reports_gui_progress_and_stops_on_close(self):
        async def run(directory):
            path = Path(directory) / "health.json"
            with patch.dict(os.environ, {"STREAMPULSE_HEALTH_FILE": str(path),
                                         "STREAMPULSE_AUTO_REFRESH": "0"}), \
                 patch.object(gui, "create_global_stats_widget", return_value=QLabel("stats")), \
                 patch.object(gui, "create_world_clock_widget", return_value=QLabel("clock")), \
                 patch.object(gui.MainWindow, "start_right_rotation"):
                window = gui.MainWindow({}, {"A": "123", "B": None})
                try:
                    await asyncio.gather(*list(window._tasks))
                    self.assertTrue(window._health_timer.isActive())
                    with patch.object(gui.fetchers, "initialize_feeds", AsyncMock(return_value={})):
                        await window.refresh_news()
                    with patch.object(gui.fetchers, "refresh_stock_quotes",
                                      AsyncMock(return_value={"A": "130", "B": None})):
                        await window.refresh_market()
                    window._health_timer.timeout.emit()
                    snapshot = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(snapshot["sequence"], 2)
                    self.assertEqual(snapshot["market"], {"available": 1, "unavailable": 1})
                    self.assertIsNotNone(snapshot["news_refresh_completed_utc"])
                    self.assertIsNotNone(snapshot["market_refresh_completed_utc"])
                    self.assertFalse(snapshot["auto_refresh"])
                finally:
                    window.close()
                self.assertFalse(window._health_timer.isActive())
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["state"], "stopped")

        with tempfile.TemporaryDirectory() as directory:
            asyncio.run(run(directory))

    def test_grid_rotation_and_capture(self):
        async def run():
            categories = ["General", "Financial", "Video Games", "Science & Tech", "Health & Environment", "Entertainment"]
            feeds = {category: [{"url": "https://example.test/rss",
                     "feed": {"feed": {"title": "Fixture News"}, "entries": [
                        {"title": f"{category}: sample headline {i+1}", "id": f"{category}-{i}",
                         "description": "Illustrative fixture text for an offline rendering test. Not real news.",
                         "published": "Fixture date"} for i in range(2)]}}] for category in categories}
            with patch.dict(os.environ, {"STREAMPULSE_AUTO_REFRESH": "0"}), \
                 patch.object(gui, "create_global_stats_widget", side_effect=lambda: QLabel("Global statistics / fixture")), \
                 patch.object(gui, "create_world_clock_widget", side_effect=lambda: QLabel("World clock / fixture")), \
                 patch.object(gui.MainWindow, "start_right_rotation"), \
                 patch.object(story_display, "fetch_image_for_story", AsyncMock(return_value=None)):
                window = gui.MainWindow(feeds, {"AAPL": "123.45", "BAD": None})
                await asyncio.gather(*list(window._tasks))
                window.show()
                self.app.processEvents()
                self.assertEqual(window.news_grid_layout.count(), 6)
                self.assertIn("General: sample headline 1", window.lower_third.headline.toolTip())
                old, stories, progress = window.story_widgets["General"]
                window.progress_timers["General"].timeout.emit()
                self.assertIsInstance(progress.value(), int)
                await window.update_story_card("General", old, stories, progress)
                new, _, _ = window.story_widgets["General"]
                self.assertIsNot(old, new)
                self.assertEqual(window.news_grid_layout.count(), 6)
                self.assertEqual(window.current_story_index["General"], 1)
                self.assertIn("Fixture News", new.findChild(QLabel, "storySource").text())
                updated = dict(feeds)
                updated["General"] = [{"url": "https://example.test/rss",
                    "feed": {"feed": {"title": "Fixture News"}, "entries": [
                        {"title": "New headline", "id": "new-id"}]}}]
                with patch.object(gui.fetchers, "initialize_feeds", AsyncMock(return_value=updated)):
                    await window.refresh_news()
                card, stories, progress = window.story_widgets["General"]
                await window.update_story_card("General", card, stories, progress)
                self.assertEqual(window.story_widgets["General"][1][0]["title"], "New headline")
                self.assertEqual(window.lower_third.headline.toolTip(), "New headline")
                with patch.object(gui.fetchers, "refresh_stock_quotes",
                                  AsyncMock(return_value={"AAPL": "130.00", "BAD": None})):
                    await window.refresh_market()
                self.assertIn("130.00", window.stock_ticker.findChild(StockTicker).ticker_text)
                self.app.processEvents()
                if os.getenv("STREAMPULSE_CAPTURE"):
                    path = Path(os.environ["STREAMPULSE_CAPTURE"])
                    path.parent.mkdir(parents=True, exist_ok=True)
                    self.assertTrue(window.grab().save(str(path)))
                window.close()
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
