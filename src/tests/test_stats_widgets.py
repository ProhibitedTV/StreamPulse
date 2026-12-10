import unittest
from concurrent.futures import Future
from unittest.mock import patch
from PyQt5.QtWidgets import QApplication
from ui import stats_widgets as stats


class StatsWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_debt_includes_source_date(self):
        with patch.object(stats, "fetch_with_retries", return_value={
            "data": [{"tot_pub_debt_out_amt": "28200000000000", "record_date": "2026-12-09"}]
        }):
            self.assertEqual(stats.fetch_us_debt(), "$28,200,000,000,000.00 (As of 2026-12-09)")

    def test_co2_uses_latest_non_null_year(self):
        with patch.object(stats, "fetch_with_retries", return_value=[{}, [
            {"date": "2025", "value": None}, {"date": "2022", "value": 34000000},
            {"date": "2023", "value": 35000000}, {"date": "2024", "value": float("nan")}
        ]]):
            self.assertEqual(stats.fetch_global_co2_emissions(), "35,000,000 kt CO2 (As of 2023)")
        with patch.object(stats, "fetch_with_retries", return_value=None):
            self.assertEqual(stats.fetch_global_co2_emissions(), "Data Unavailable")

    def test_refresh_has_one_pending_per_source_and_updates_on_poll(self):
        futures = [Future(), Future()]
        for future in futures:
            future.set_running_or_notify_cancel()
        widget = stats.create_global_stats_widget()
        try:
            with patch.object(stats, "run_in_thread", side_effect=futures) as submit:
                widget.show()
                widget.request_refresh()
                self.assertEqual(submit.call_count, 2)
                futures[0].set_result("Fixture debt")
                futures[1].set_result("Fixture emissions")
                self.assertIn("Fetching", widget.labels["US National Debt"].text())
                widget.poll_results()
                self.assertIn("Fixture debt", widget.labels["US National Debt"].text())
                self.assertIn("Fixture emissions", widget.labels["Global CO2 Emissions"].text())
                self.assertFalse(widget._pending)
                self.assertTrue(widget.refresh_timer.isActive())
                self.assertTrue(widget.poll_timer.isActive())
            widget.hide()
            self.assertFalse(widget.refresh_timer.isActive())
            self.assertFalse(widget.poll_timer.isActive())
        finally:
            widget.close()

    def test_refresh_retains_last_good_and_handles_failure(self):
        widget = stats.create_global_stats_widget()
        name = "US National Debt"
        try:
            widget._display_result(name, "Fixture debt")
            failure = Future()
            failure.set_exception(RuntimeError("offline"))
            widget._pending[name] = failure
            widget.poll_results()
            self.assertIn("Fixture debt / RETAINED", widget.labels[name].text())
            widget._display_result(name, "Recovered")
            self.assertNotIn("RETAINED", widget.labels[name].text())
            self.assertIn("Recovered", widget.labels[name].text())
        finally:
            widget.close()

    def test_hide_cancels_queued_work_and_does_not_overlap_running_work(self):
        running, queued, replacement = Future(), Future(), Future()
        running.set_running_or_notify_cancel()
        widget = stats.create_global_stats_widget()
        try:
            with patch.object(stats, "run_in_thread", side_effect=[running, queued, replacement]) as submit:
                widget.show()
                widget.hide()
                self.assertTrue(queued.cancelled())
                self.assertEqual(len(widget._pending), 1)
                widget.show()
                self.assertEqual(submit.call_count, 3)
                self.assertEqual(len(widget._pending), 2)
        finally:
            widget.close()

    def test_world_clock_timer_tracks_visibility(self):
        widget = stats.create_world_clock_widget()
        try:
            widget.show()
            self.assertTrue(widget.clock_timer.isActive())
            self.assertTrue(widget.labels["UTC"].text().startswith("UTC: "))
            widget.hide()
            self.assertFalse(widget.clock_timer.isActive())
            widget.show()
            self.assertTrue(widget.clock_timer.isActive())
        finally:
            widget.close()


if __name__ == "__main__":
    unittest.main()
