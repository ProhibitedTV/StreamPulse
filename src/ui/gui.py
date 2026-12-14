"""
ui/gui.py

This module defines the main graphical user interface (GUI) for the StreamPulse application. It is responsible for
rendering and managing the layout of dynamic content such as news stories, sentiment analysis, stock ticker,
and various widgets like global statistics and a world clock.

Key Features:
    - Displays a grid of news stories on the left side of the screen, which automatically rotates every 30 seconds.
    - Integrates with a text-to-speech (TTS) engine to provide vocal feedback based on sentiment analysis.
    - Displays sentiment analysis results on the right side of the screen, synchronized with TTS speech.
    - Handles multiple widgets including a stock ticker, global statistics, and a world clock.
    - Fetches and processes news stories from external feeds and updates the UI accordingly.
    - Allows independent rotation of story cards (left side) and sentiment analysis (right side), ensuring smooth user experience.
    - Progress bars and timers are used to visually represent the rotation of story cards.

Main Classes:
    - MainWindow: The main GUI window, responsible for initializing layouts, fetching data, and managing updates.
    
Main Functions:
    - setup_main_frame: Initializes the layout, including the news grid, sentiment widget, stock ticker, and stats widgets.
    - start_left_rotation: Rotates through story cards on the left side every 30 seconds, independent of other widgets.
    - start_right_rotation: Updates the sentiment analysis widget based on the TTS engine and story content.
    - update_news_grid: Populates the news grid with story cards fetched from external feeds.
    - get_current_sentiment_analysis: Fetches the sentiment analysis result for the currently displayed news story.
    - start_progress_bar: Manages the progress bar for each story card during its display period.

Dependencies:
    - PyQt5: For building and managing the GUI components.
    - asyncio: For handling asynchronous tasks and avoiding UI blocking.
    - TTS Engine: For integrating text-to-speech functionality.
    - api/sentiment: For performing sentiment analysis on the news stories.
    - ui/story_display: For handling the display of individual news stories.
    - ui/stock_ticker: For displaying stock prices in a ticker format.
    - ui/stats_widgets: For adding global statistics and world clock widgets.

This file manages the visual layout, real-time updates, and smooth transitions between dynamic elements in the StreamPulse application.
"""

import os
import logging
import asyncio
from PyQt5.QtWidgets import QVBoxLayout, QHBoxLayout, QFrame, QWidget, QGridLayout, QMainWindow, QSizePolicy, QScrollArea, QTextEdit, QLabel
from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QPalette, QBrush, QPixmap
from ui.story_display import create_story_card, clear_widgets, collect_stories
from ui.lower_third import LowerThird
from api.sentiment import analyze_text, processed_story_ids
from api.tts_engine import tts_is_speaking
from ui.stock_ticker import create_stock_ticker_widget, StockTicker, format_stock_data
from api import fetchers
from api.broadcast_health import BroadcastHealth, utc_now
from api.refresh import merge_feeds, health, interval, valid_quote, AnalysisBackoff
from ui.stats_widgets import create_global_stats_widget, create_world_clock_widget

# Set up logging
logging.basicConfig(level=logging.INFO)

class MainWindow(QMainWindow):
    def __init__(self, feeds_data, stock_data):
        super().__init__()
        self.setWindowTitle("StreamPulse News")
        self.setFixedSize(1920, 1080)

        self.setStyleSheet("QMainWindow { background: #08111f; }")
        self.feeds_data = feeds_data
        self.stock_data = stock_data
        self.current_story_index = {}
        self.progress_timers = {}
        self.story_widgets = {}
        self.sentiment_category_index = 0
        self._grid_lock = asyncio.Lock()
        self._analysis_active = False
        self._analysis_backoff = AnalysisBackoff()
        self._featured_story = None
        self._featured_category = ''
        self._auto_refresh = os.getenv('STREAMPULSE_AUTO_REFRESH', '1') != '0'
        self.setup_main_frame()

    def setup_main_frame(self):
        self.central_widget = QWidget(self)
        self.setCentralWidget(self.central_widget)

        self.main_layout = QVBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(24, 16, 24, 16)
        self.main_layout.setSpacing(12)
        header = QFrame(self.central_widget)
        header.setStyleSheet("background: #112439; border-radius: 5px;")
        header.setFixedHeight(66)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 0, 18, 0)
        brand = QLabel(os.environ.get("STREAMPULSE_BRAND", "STREAM PULSE"), header)
        brand.setTextFormat(Qt.PlainText)
        brand.setStyleSheet("font-size: 32px; font-weight: 800; color: #f2f7ff;")
        header_layout.addWidget(brand)
        header_layout.addStretch()
        mode = QLabel("NEWS DESK  /  RSS SOURCES  /  AI COMMENTARY", header)
        mode.setStyleSheet("font-size: 17px; font-weight: bold; color: #6dd9e8;")
        header_layout.addWidget(mode)
        self.feed_status = QLabel('', header)
        self.feed_status.setStyleSheet('font-size: 14px; color: #c4d1df;')
        header_layout.addWidget(self.feed_status)
        self.main_layout.addWidget(header)
        content_layout = QHBoxLayout()
        content_layout.setSpacing(16)

        # Left side (story cards)
        left_layout = QVBoxLayout()
        content_layout.addLayout(left_layout, stretch=3)

        self.news_grid_layout = QGridLayout()
        self.news_grid_frame = QFrame(self.central_widget)
        self.news_grid_layout.setSpacing(12)
        self.news_grid_layout.setContentsMargins(0, 0, 0, 0)
        self.news_grid_frame.setLayout(self.news_grid_layout)
        left_layout.addWidget(self.news_grid_frame)

        # Right side (stats and sentiment)
        right_layout = QVBoxLayout()
        content_layout.addLayout(right_layout, stretch=1)

        global_stats_widget = create_global_stats_widget()
        right_layout.addWidget(global_stats_widget)

        world_clock_widget = create_world_clock_widget()
        right_layout.addWidget(world_clock_widget)

        analysis_header = QLabel("AI COMMENTARY  /  NOT VERIFIED REPORTING")
        analysis_header.setWordWrap(True)
        analysis_header.setStyleSheet("font-size: 17px; font-weight: bold; color: #6dd9e8;")
        right_layout.addWidget(analysis_header)

        scroll_area = QScrollArea(self.central_widget)
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("border: none;")
        self.sentiment_label = QTextEdit("Sentiment Analysis: Loading...", self.central_widget)
        self.sentiment_label.setStyleSheet("""
            font-size: 21px; padding: 15px; color: #e6eef8;
            background-color: #112439; border-radius: 5px;
        """)
        self.sentiment_label.setReadOnly(True)
        scroll_area.setWidget(self.sentiment_label)
        right_layout.addWidget(scroll_area)

        self.main_layout.addLayout(content_layout)

        self.lower_third = LowerThird(self.central_widget,
            animate=os.getenv('STREAMPULSE_REDUCED_MOTION', '0') != '1')
        self.main_layout.addWidget(self.lower_third)

        # Stock ticker
        self.stock_ticker = create_stock_ticker_widget(self.stock_data)
        self.stock_ticker.setFixedHeight(40)
        self.stock_ticker.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.main_layout.addWidget(self.stock_ticker)

        self._closing = False
        self._tasks = set()
        self._update_feed_status()
        health_path = os.getenv("STREAMPULSE_HEALTH_FILE", "").strip()
        self._health = BroadcastHealth(health_path) if health_path else None
        self._health_timer = QTimer(self)
        if self._health is not None:
            self._health_timer.timeout.connect(self._publish_health)
            self._health_timer.start(10000)
            self._publish_health()
        self._schedule(self._initialize_news())

    def _publish_health(self, state="running"):
        if self._health is None:
            return
        available = sum(valid_quote(value) for value in self.stock_data.values())
        self._health.publish(
            rss=health(self.feeds_data),
            quotes=(available, len(self.stock_data) - available),
            cards=len(self.story_widgets), ai_active=self._analysis_active,
            speech_busy=tts_is_speaking(), auto_refresh=self._auto_refresh,
            state=state,
        )

    def _schedule(self, coroutine):
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _initialize_news(self):
        await self.update_news_grid()
        self._show_first_feature()
        if not self._closing:
            QTimer.singleShot(30000, self.start_left_rotation)
            self.start_right_rotation()
            if self._auto_refresh:
                self._schedule(self._refresh_loop(
                    self.refresh_news, interval("STREAMPULSE_RSS_REFRESH_SECONDS", 300)))
                self._schedule(self._refresh_loop(
                    self.refresh_market, interval("STREAMPULSE_MARKET_REFRESH_SECONDS", 900)))

    def _show_first_feature(self):
        if self.story_widgets:
            category, (_, stories, _) = next(iter(self.story_widgets.items()))
            self._feature(stories[self.current_story_index.get(category, 0) % len(stories)], category)
        else:
            self._feature(None, "")

    def _feature(self, story, category):
        self._featured_story = dict(story) if story else None
        self._featured_category = category
        self.lower_third.set_story(self._featured_story, category)

    async def _refresh_loop(self, refresh, seconds):
        while not self._closing:
            await asyncio.sleep(seconds)
            try:
                await refresh()
            except Exception:
                logging.exception("Refresh failed")

    def _update_feed_status(self):
        fresh, retained, unavailable = health(self.feeds_data)
        self.feed_status.setText(f"RSS {fresh} received / {retained} retained / {unavailable} unavailable")

    async def refresh_news(self):
        incoming = await fetchers.initialize_feeds()
        if self._closing:
            return
        async with self._grid_lock:
            self.feeds_data = merge_feeds(self.feeds_data, incoming)
            self._update_feed_status()
            available = {category for category, feeds in list(self.feeds_data.items())[:6]
                         if collect_stories(feeds)}
            if available != set(self.story_widgets):
                await self.update_news_grid()
                if not tts_is_speaking() and not self._analysis_active:
                    self._show_first_feature()
            if self._featured_story:
                for item in collect_stories(self.feeds_data.get(self._featured_category, [])):
                    if (item.get('link') or item.get('id') or item.get('title')) == (self._featured_story.get('link') or self._featured_story.get('id') or self._featured_story.get('title')):
                        self._feature(item, self._featured_category)
                        break
            if self._health is not None:
                self._health.news_completed_at = utc_now()

    async def refresh_market(self):
        quotes = await fetchers.refresh_stock_quotes(list(self.stock_data) or fetchers.STOCKS)
        if self._closing:
            return
        self.stock_data = {symbol: value if valid_quote(value) else None
                           for symbol, value in quotes.items()}
        ticker = self.stock_ticker.findChild(StockTicker)
        if ticker is not None:
            ticker.set_ticker_text(format_stock_data(self.stock_data))
        if self._health is not None:
            self._health.market_completed_at = utc_now()

    def closeEvent(self, event):
        self._closing = True
        self._health_timer.stop()
        self._publish_health(state="stopped")
        for task in list(self._tasks):
            task.cancel()
        for timer in self.progress_timers.values():
            timer.stop()
        super().closeEvent(event)

    def start_left_rotation(self):
        if self._closing:
            return

        async def rotate_story_cards():
            try:
                async with self._grid_lock:
                    tasks = [
                        self.update_story_card(category, card, stories, progress)
                        for category, (card, stories, progress) in list(self.story_widgets.items())
                    ]
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                for result in results:
                    if isinstance(result, Exception):
                        logging.error("Story rotation failed: %s", result)
            finally:
                if not self._closing:
                    QTimer.singleShot(30000, self.start_left_rotation)

        self._schedule(rotate_story_cards())

    def start_right_rotation(self):
        """Analyze at most one unseen story when narration is idle."""
        if self._closing:
            return

        async def monitor():
            delay = 1000
            try:
                if not tts_is_speaking():
                    title, result = await self.get_current_sentiment_analysis()
                    if result == "error":
                        delay = self._analysis_backoff.failed()
                    elif result and result != "already_processed":
                        self._analysis_backoff.reset()
                        self.sentiment_label.setPlainText(
                            f"Story: {title}\n\nAI analysis: {result}"
                        )
            except Exception:
                logging.exception("Sentiment rotation failed")
                delay = self._analysis_backoff.failed()
            finally:
                if not self._closing:
                    QTimer.singleShot(delay, self.start_right_rotation)

        self._schedule(monitor())

    async def update_story_card(self, category, story_card, stories, progress_bar):
        if not stories:
            return
        current_index = self.current_story_index.get(category, 0)
        current = stories[current_index % len(stories)]
        latest = collect_stories(self.feeds_data.get(category, [])) or stories

        def key(story):
            return story.get("link") or story.get("id") or (story.get("source"), story.get("title"))

        old_keys = {key(story) for story in stories}
        next_index = next((i for i, item in enumerate(latest) if key(item) not in old_keys), None)
        if next_index is None:
            position = next((i for i, item in enumerate(latest) if key(item) == key(current)), -1)
            next_index = (position + 1) % len(latest)
        stories = latest
        # Build before replacing: the previous headline stays visible during image fetch.
        new_card, new_progress = await create_story_card(
            stories[next_index], category, self.news_grid_frame
        )
        if self._closing:
            new_card.deleteLater()
            return
        index = self.news_grid_layout.indexOf(story_card)
        if index < 0:
            new_card.deleteLater()
            return
        row, col, row_span, col_span = self.news_grid_layout.getItemPosition(index)
        timer = self.progress_timers.pop(category, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        self.news_grid_layout.removeWidget(story_card)
        story_card.hide()
        story_card.deleteLater()
        self.news_grid_layout.addWidget(new_card, row, col, row_span, col_span)
        self.current_story_index[category] = next_index
        self.story_widgets[category] = (new_card, stories, new_progress)
        self.start_progress_bar(new_progress, category, 30)
        if self._featured_category == category and not tts_is_speaking() and not self._analysis_active:
            self._feature(stories[next_index], category)

    async def get_current_sentiment_analysis(self):
        """Visit visible categories round-robin, skipping analyzed stories."""
        categories = list(self.story_widgets)
        for _ in categories:
            index = self.sentiment_category_index % len(categories)
            self.sentiment_category_index = index + 1
            category = categories[index]
            _, stories, _ = self.story_widgets[category]
            if not stories:
                continue
            story = stories[self.current_story_index.get(category, 0) % len(stories)]
            title = story.get("title") or "No title available"
            description = story.get("description") or ""
            story_id = story.get("id") or story.get("link") or (category, title)
            if story_id in processed_story_ids:
                continue
            self._feature(story, category)
            self._analysis_active = True
            try:
                result = await analyze_text(
                    f"Title: {title}. Description: {description}",
                    root=self, label=self.sentiment_label, story_id=story_id,
                )
                if self._health is not None:
                    self._health.ai_last_result = (
                        "error" if result == "error" else
                        "already_processed" if result == "already_processed" else
                        "success" if result else "no_result")
                    self._health.ai_completed_at = utc_now()
                return title, result
            except Exception:
                if self._health is not None:
                    self._health.ai_last_result = "error"
                    self._health.ai_completed_at = utc_now()
                raise
            finally:
                self._analysis_active = False
        return None, None

    def start_progress_bar(self, progress_bar, category, duration_seconds):
        progress_bar.setRange(0, 100)
        progress_bar.setValue(0)
        progress_interval = 1000  # 1 second interval
        elapsed = 0

        def update_progress():
            nonlocal elapsed
            elapsed += 1
            progress_bar.setValue(min(100, round(elapsed * 100 / duration_seconds)))
            if elapsed >= duration_seconds:
                progress_timer.stop()

        if category in self.progress_timers:
            self.progress_timers[category].stop()
            self.progress_timers[category].deleteLater()

        progress_timer = QTimer(self)
        progress_timer.timeout.connect(update_progress)
        progress_timer.start(progress_interval)

        self.progress_timers[category] = progress_timer

    async def update_news_grid(self):
        if self.news_grid_layout is None:
            logging.error("News grid layout not initialized.")
            return

        categories = list(self.feeds_data.keys())[:6]
        clear_widgets(self.news_grid_frame)
        self.story_widgets.clear()
        for timer in self.progress_timers.values():
            timer.stop()
            timer.deleteLater()
        self.progress_timers.clear()

        row, col = 0, 0
        max_columns = 2

        for category in categories:
            feeds = self.feeds_data.get(category, [])
            if not isinstance(feeds, list):
                logging.error(f"Feeds for category {category} are not a list: {feeds}")
                continue

            stories = collect_stories(feeds)

            if not stories:
                logging.warning(f"No stories found for category: {category}")
                continue

            self.current_story_index[category] = 0
            story_card, progress_bar = await create_story_card(stories[0], category, self.news_grid_frame)
            self.news_grid_layout.addWidget(story_card, row, col)

            self.story_widgets[category] = (story_card, stories, progress_bar)
            self.start_progress_bar(progress_bar, category, 30)

            col += 1
            if col >= max_columns:
                col = 0
                row += 1

        if not self.story_widgets:
            empty = QLabel("NEWS FEEDS UNAVAILABLE  /  No headlines received")
            empty.setStyleSheet("color: #e6eef8; font-size: 26px;")
            self.news_grid_layout.addWidget(empty, 0, 0)
