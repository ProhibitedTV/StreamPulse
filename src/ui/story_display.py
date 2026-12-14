"""Broadcast story cards and safe RSS presentation helpers."""
import logging
import os
from html import unescape
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from PyQt5.QtWidgets import QLabel, QWidget, QVBoxLayout, QHBoxLayout, QProgressBar, QSizePolicy
from PyQt5.QtGui import QPixmap, QFontMetrics
from PyQt5.QtCore import QSize, Qt
from api.fetchers import fetch_image

DEFAULT_IMAGE = os.path.join(os.path.dirname(__file__), "..", "..", "images", "default.png")


def plain(value):
    return " ".join(BeautifulSoup(unescape(str(value or "")), "html.parser").get_text(" ").split())


def source_name(feed, url):
    title = plain(feed.get("feed", {}).get("title", ""))
    if title:
        return title
    try:
        return urlsplit(url).hostname or "Unknown source"
    except ValueError:
        return "Unknown source"


MAX_STORIES_PER_FEED = 25


def collect_stories(feeds):
    """Interleave source queues; preserve attribution and deduplicate per category."""
    queues, seen = [], set()
    for item in feeds:
        feed = item.get("feed", {})
        source = source_name(feed, item.get("url", ""))
        queue = []
        for entry in feed.get("entries", []):
            title = plain(entry.get("title"))
            if not title:
                continue
            key = entry.get("link") or entry.get("id") or (source, title.casefold())
            if key in seen:
                continue
            seen.add(key)
            story = dict(entry)
            story.update(title=title, description=plain(entry.get("description") or entry.get("summary")),
                         source=source, published=plain(entry.get("published") or entry.get("updated")),
                         retained=bool(item.get("retained")))
            queue.append(story)
            if len(queue) >= MAX_STORIES_PER_FEED:
                break
        if queue:
            queues.append(queue)
    return [queue[index] for index in range(MAX_STORIES_PER_FEED)
            for queue in queues if index < len(queue)]

def clear_widgets(frame):
    layout = frame.layout()
    if layout is not None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()


async def fetch_image_for_story(story):
    candidates = [item.get("url") for item in story.get("media_thumbnail", []) or []
                  if isinstance(item, dict)]
    candidates += [item.get("href") for item in story.get("links", []) or []
                   if isinstance(item, dict) and item.get("rel") == "enclosure"
                   and str(item.get("type", "")).startswith("image/")]
    for url in candidates:
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            continue
        try:
            return await fetch_image(url, 320, 180)
        except Exception:
            logging.exception("Story image unavailable")
    return None


def label(text, parent, style):
    widget = QLabel(text, parent)
    widget.setTextFormat(Qt.PlainText)
    widget.setStyleSheet(style)
    return widget


async def create_story_card(story, category, parent_frame):
    pixmap = await fetch_image_for_story(story)
    card = QWidget(parent_frame)
    card.setObjectName("broadcastCard")
    card.setStyleSheet("QWidget#broadcastCard { background: #112439; border: 1px solid #28445f; border-radius: 5px; }")
    card.setMinimumSize(0, 0)
    card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 10, 14, 8)
    layout.setSpacing(6)

    meta = label(plain(category).upper() + "  /  " + plain(story.get("source") or "Unknown source"),
                 card, "color: #6dd9e8; font-size: 15px; font-weight: bold;")
    meta.setObjectName("storySource")
    meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    meta.setFixedHeight(24)
    layout.addWidget(meta)

    headline = label(plain(story.get("title")) or "No headline available", card,
                     "color: #f4f8ff; font-size: 23px; font-weight: bold;")
    headline.setWordWrap(True)
    headline.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    headline.setFixedHeight(60)
    layout.addWidget(headline)

    body = QHBoxLayout()
    body.setSpacing(12)
    image = QLabel(card)
    image.setFixedSize(186, 105)
    image.setAlignment(Qt.AlignCenter)
    if pixmap is None or pixmap.isNull():
        pixmap = QPixmap(DEFAULT_IMAGE)
    if not pixmap.isNull():
        image.setPixmap(pixmap.scaled(QSize(186, 105), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    body.addWidget(image)
    summary = label(plain(story.get("description"))[:220] or "No summary supplied.", card,
                    "color: #c4d1df; font-size: 17px;")
    summary.setWordWrap(True)
    summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
    body.addWidget(summary, 1)
    layout.addLayout(body, 1)

    published = plain(story.get("published")) or "Publication time not supplied"
    if story.get("retained"):
        published = "RETAINED FEED  /  " + published
    time_label = label(published, card, "color: #92a7bd; font-size: 13px;")
    time_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    layout.addWidget(time_label)
    progress = QProgressBar(card)
    progress.setTextVisible(False)
    progress.setFixedHeight(4)
    progress.setStyleSheet("QProgressBar { background: #263d54; border: 0; } QProgressBar::chunk { background: #6dd9e8; }")
    layout.addWidget(progress)
    return card, progress
