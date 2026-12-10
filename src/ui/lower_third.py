"""Attributed, animated broadcast lower third."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, QTimer
from PyQt5.QtGui import QFontMetrics
from PyQt5.QtWidgets import QFrame, QLabel, QHBoxLayout, QVBoxLayout, QGraphicsOpacityEffect, QSizePolicy

from ui.story_display import plain


def publication_time(value):
    """Accept explicit timezone-aware publication times; never infer missing timezones."""
    if not value:
        return None
    try:
        timestamp = parsedate_to_datetime(value)
    except (ValueError, TypeError, OverflowError):
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, TypeError, AttributeError, OverflowError):
            return None
    if timestamp is None or timestamp.tzinfo is None:
        return None
    return timestamp.astimezone(timezone.utc)


def headline_status(story, now=None):
    if not story:
        return "NEWS DESK"
    if story.get("retained"):
        return "RETAINED FEED"
    published = publication_time(story.get("published"))
    now = now or datetime.now(timezone.utc)
    if published is not None and 0 <= (now - published).total_seconds() <= 3600:
        return "RECENTLY PUBLISHED"
    return "FEATURED HEADLINE"


class LowerThird(QFrame):
    def __init__(self, parent=None, animate=True):
        super().__init__(parent)
        self.setObjectName("lowerThird")
        self.setFixedHeight(86)
        self.setStyleSheet("QFrame#lowerThird { background: #112439; border: 1px solid #28445f; border-radius: 5px; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(18)
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setFixedWidth(220)
        self.status.setFixedHeight(60)
        layout.addWidget(self.status)
        column = QVBoxLayout()
        column.setSpacing(1)
        self.headline = QLabel(self)
        self.headline.setTextFormat(Qt.PlainText)
        self.headline.setStyleSheet("font-size: 26px; font-weight: bold; color: #f4f8ff;")
        self.headline.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.metadata = QLabel(self)
        self.metadata.setTextFormat(Qt.PlainText)
        self.metadata.setStyleSheet("font-size: 15px; color: #c4d1df;")
        self.metadata.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        column.addWidget(self.headline)
        column.addWidget(self.metadata)
        layout.addLayout(column, 1)
        self._headline_text = ""
        self._metadata_text = ""
        self._key = None
        self._animate = animate
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(1.0)
        self.setGraphicsEffect(self._opacity)
        self._transition = QPropertyAnimation(self._opacity, b"opacity", self)
        self._transition.setDuration(280)
        self._transition.setEasingCurve(QEasingCurve.OutCubic)
        self._story = None
        self._category = ""
        self.set_story(None)
        # Freshness must expire even while a headline is pinned for narration.
        self._freshness_timer = QTimer(self)
        self._freshness_timer.setInterval(1000)
        self._freshness_timer.timeout.connect(self.refresh_status)
        self._freshness_timer.start()

    def _fit_text(self):
        for label, text in ((self.headline, self._headline_text), (self.metadata, self._metadata_text)):
            label.setText(QFontMetrics(label.font()).elidedText(
                text, Qt.ElideRight, max(1, label.contentsRect().width())))
            label.setToolTip(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_text()

    def refresh_status(self):
        """Re-evaluate time-sensitive status without changing the selected story."""
        self.set_story(self._story, self._category)

    def set_story(self, story, category="", now=None):
        self._story = dict(story) if story else None
        self._category = category
        status = headline_status(self._story, now)
        story = story or {}
        title = plain(story.get("title")) or "Awaiting attributed headlines"
        source = plain(story.get("source")) or "Source unavailable"
        published = plain(story.get("published")) or "Publication time not supplied"
        metadata = " / ".join(filter(None, (plain(category), source, published))) if story else "RSS news desk"
        key = (title, metadata, status)
        if key == self._key:
            return
        self._key = key
        self._headline_text = title
        self._metadata_text = metadata
        self.status.setText(status)
        background = "#e6bd70" if status == "RETAINED FEED" else "#6dd9e8"
        self.status.setStyleSheet(f"font-size: 15px; font-weight: bold; color: #08111f; background: {background}; border-radius: 3px;")
        self._fit_text()
        if self._animate and self.isVisible():
            self._transition.stop()
            self._transition.setStartValue(0.35)
            self._transition.setEndValue(1.0)
            self._transition.start()
