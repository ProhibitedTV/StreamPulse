"""Refresh policy for unattended news operation."""
import math
import os
from datetime import datetime, timezone


def interval(name, default):
    try:
        return max(30, min(86400, int(os.environ.get(name, default))))
    except ValueError:
        return default


def merge_feeds(previous, incoming):
    if not incoming:
        return {category: [dict(item, retained=True) for item in items]
                for category, items in previous.items()}
    result = {}
    for category, items in incoming.items():
        old = {item.get("url"): item for item in previous.get(category, [])}
        merged = []
        for item in items:
            url = item.get("url")
            if item.get("feed", {}).get("entries"):
                merged.append(dict(item, retained=False))
            elif url in old and old[url].get("feed", {}).get("entries"):
                merged.append(dict(old[url], retained=True))
            else:
                merged.append(dict(item, retained=True))
        result[category] = merged
    return result


def health(feeds):
    fresh = retained = unavailable = 0
    for items in feeds.values():
        for item in items:
            if not item.get("feed", {}).get("entries"):
                unavailable += 1
            elif item.get("retained"):
                retained += 1
            else:
                fresh += 1
    return fresh, retained, unavailable


def valid_quote(value):
    try:
        number = float(value)
        return math.isfinite(number) and number > 0
    except (TypeError, ValueError):
        return False


class AnalysisBackoff:
    """Event-loop-owned bounded retry schedule for failed AI commentary."""
    INITIAL_MS = 15000
    MAX_MS = 300000

    def __init__(self):
        self.reset()

    def failed(self):
        delay = self._next_ms
        self._next_ms = min(delay * 2, self.MAX_MS)
        return delay

    def reset(self):
        self._next_ms = self.INITIAL_MS
