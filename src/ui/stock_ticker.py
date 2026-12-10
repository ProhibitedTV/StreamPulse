"""Pixel-scrolling market ticker with bounded text and explicit availability."""
import math
from PyQt5.QtWidgets import QWidget, QLabel, QHBoxLayout
from PyQt5.QtCore import QTimer, Qt, QElapsedTimer
from PyQt5.QtGui import QPainter, QColor, QFont, QFontMetrics


def format_stock_data(stock_data):
    quotes = []
    for symbol, price in stock_data.items():
        try:
            number = float(price)
            if not math.isfinite(number) or number <= 0:
                raise ValueError()
            value = f"{number:,.2f}"
        except (TypeError, ValueError):
            value = "N/A"
        quotes.append(f"{symbol}  {value}")
    return "     •     ".join(quotes) or "Quotes unavailable"


class StockTicker(QWidget):
    def __init__(self, stock_data, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.setFont(QFont("Sans Serif", 13))
        self._offset = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self.set_ticker_text(format_stock_data(stock_data))
        self.scroll_timer = QTimer(self)
        self.scroll_timer.timeout.connect(self.scroll_ticker)
        self.scroll_timer.start(16)

    def set_ticker_text(self, text):
        self.ticker_text = (text or "Quotes unavailable") + "        •        "
        self._offset = 0.0
        self._clock.restart()
        self.update()

    def scroll_ticker(self):
        elapsed = min(self._clock.restart(), 100)
        span = max(1, QFontMetrics(self.font()).horizontalAdvance(self.ticker_text))
        self._offset = (self._offset + elapsed * 0.07) % span
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#112439"))
        painter.setPen(QColor("#e6eef8"))
        painter.setFont(self.font())
        fm = painter.fontMetrics()
        span = max(1, fm.horizontalAdvance(self.ticker_text))
        baseline = (self.height() - fm.height()) // 2 + fm.ascent()
        x = -int(self._offset)
        while x < self.width():
            painter.drawText(x, baseline, self.ticker_text)
            x += span


def create_stock_ticker_widget(stock_data):
    frame = QWidget()
    frame.setStyleSheet("background: #112439;")
    layout = QHBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    label = QLabel("  MARKET SNAPSHOT / MAY BE DELAYED  ")
    label.setStyleSheet("color: #08111f; background: #6dd9e8; font-size: 15px; font-weight: bold;")
    label.setAlignment(Qt.AlignCenter)
    label.setFixedHeight(40)
    layout.addWidget(label)
    layout.addWidget(StockTicker(stock_data, frame), 1)
    return frame
