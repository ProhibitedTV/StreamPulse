"""Opt-in local heartbeat for an external broadcast supervisor."""
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class BroadcastHealth:
    """Small, atomic snapshots; no remote endpoint or story content."""

    def __init__(self, path):
        self.path = Path(path)
        self.started = monotonic()
        self.sequence = 0
        self.last_write_error = False
        self.news_completed_at = None
        self.market_completed_at = None
        self.ai_last_result = "not_started"
        self.ai_completed_at = None

    def publish(self, *, rss, quotes, cards, ai_active, speech_busy,
                auto_refresh, state="running"):
        self.sequence += 1
        snapshot = {
            "schema_version": 1,
            "pid": os.getpid(),
            "sequence": self.sequence,
            "heartbeat_utc": utc_now(),
            "uptime_seconds": round(max(0, monotonic() - self.started), 3),
            "state": state,
            "auto_refresh": bool(auto_refresh),
            "rss": dict(zip(("received", "retained", "unavailable"), rss)),
            "market": {"available": quotes[0], "unavailable": quotes[1]},
            "visible_categories": cards,
            "news_refresh_completed_utc": self.news_completed_at,
            "market_refresh_completed_utc": self.market_completed_at,
            "ai_active": bool(ai_active),
            "ai_last_result": self.ai_last_result,
            "ai_completed_utc": self.ai_completed_at,
            "speech_busy": bool(speech_busy),
        }
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    prefix=".streampulse-health-", delete=False) as handle:
                temporary = handle.name
                json.dump(snapshot, handle, separators=(",", ":"))
                handle.write("\n")
            os.replace(temporary, self.path)
            temporary = None
        except OSError:
            if not self.last_write_error:
                logging.exception("Unable to publish StreamPulse heartbeat")
            self.last_write_error = True
            return False
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        if self.last_write_error:
            logging.info("StreamPulse heartbeat publishing recovered")
        self.last_write_error = False
        return True
