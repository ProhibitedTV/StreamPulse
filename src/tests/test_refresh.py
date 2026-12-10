import unittest
from unittest.mock import patch
from api.refresh import merge_feeds, health, valid_quote, interval
from api import fetchers


def item(url, title=None):
    return {"url": url, "feed": {"entries": [{"title": title}] if title else []}}


class RefreshTests(unittest.TestCase):
    def test_partial_failure(self):
        before = {"General": [item("a", "old a"), item("b", "old b")]}
        after = merge_feeds(before, {"General": [item("a"), item("b", "new b"), item("c")]})
        self.assertEqual(health(after), (1, 1, 1))
        self.assertEqual(after["General"][0]["feed"]["entries"][0]["title"], "old a")

    def test_config_failure(self):
        before = {"General": [item("a", "old")]}
        self.assertEqual(health(merge_feeds(before, {})), (0, 1, 0))

    def test_values(self):
        self.assertTrue(valid_quote("42.10"))
        for value in (None, {}, "nan", "inf", -1, 0):
            self.assertFalse(valid_quote(value))
        with patch.dict("os.environ", {"TEST_INTERVAL": "1"}):
            self.assertEqual(interval("TEST_INTERVAL", 300), 30)


class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_market_refresh(self):
        async def fetch(symbol):
            if symbol == "BAD":
                raise OSError("offline")
            return "12.34"
        with patch.object(fetchers, "fetch_stock_price", side_effect=fetch):
            self.assertEqual(await fetchers.refresh_stock_quotes(["OK", "BAD"]),
                             {"OK": "12.34", "BAD": None})
