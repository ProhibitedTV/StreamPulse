"""Qt-thread-safe source statistics and world-clock widgets."""
import logging
import math
import requests
from datetime import datetime
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget
from PyQt5.QtCore import QTimer, Qt
from pytz import timezone
import pytz
from utils.threading import run_in_thread
import time

# Set up basic logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Constants for fetching URLs
US_DEBT_URL = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
CO2_EMISSIONS_URL = "https://api.worldbank.org/v2/country/WLD/indicator/EN.ATM.CO2E.KT?format=json"

def fetch_with_retries(url, params=None, retries=3, delay=2):
    """
    Fetches data from a given URL with retries.

    Args:
        url (str): The URL to fetch data from.
        params (dict, optional): The parameters to pass with the request.
        retries (int): Number of retries to attempt.
        delay (int): Delay between retries.

    Returns:
        dict or None: The JSON response if successful, None otherwise.
    """
    for attempt in range(retries):
        try:
            logging.info(f"Fetching data from {url}, attempt {attempt + 1}...")
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            logging.error(f"Error fetching data from {url}: {e}")
            if attempt < retries - 1:
                logging.info(f"Retrying in {delay} seconds...")
                time.sleep(delay)
            else:
                logging.error(f"Failed to fetch data after {retries} attempts.")
    return None

def fetch_us_debt():
    """
    Fetches the U.S. National Debt using the Treasury Fiscal Data API.

    Returns:
        str: Formatted U.S. national debt amount or "Data Unavailable" if an error occurs.
    """
    try:
        logging.info("Fetching U.S. National Debt data...")
        params = {
            "fields": "tot_pub_debt_out_amt,record_date",
            "sort": "-record_date",
            "page[number]": 1,
            "page[size]": 1
        }
        data = fetch_with_retries(US_DEBT_URL, params=params)

        if data and 'data' in data and len(data['data']) > 0:
            latest_debt = data['data'][0]['tot_pub_debt_out_amt']
            record_date = data['data'][0]['record_date']
            debt_formatted = f"${float(latest_debt):,.2f} (As of {record_date})"
            logging.info(f"Fetched U.S. National Debt: {debt_formatted}")
            return debt_formatted
        else:
            logging.error("Debt data unavailable in the API response structure.")
            return "Data Unavailable"
    except Exception as e:
        logging.error(f"Error processing U.S. national debt: {e}")
        return "Data Unavailable"

def fetch_global_co2_emissions():
    """
    Fetches global CO2 emissions data from the World Bank API.

    Returns:
        str: Formatted global CO2 emissions amount or "Data Unavailable" if an error occurs.
    """
    try:
        logging.info("Fetching global CO2 emissions data...")
        data = fetch_with_retries(CO2_EMISSIONS_URL)

        if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
            records = []
            for row in data[1]:
                if not isinstance(row, dict):
                    continue
                value, year = row.get("value"), row.get("date")
                if (isinstance(value, (int, float)) and not isinstance(value, bool)
                        and math.isfinite(value) and value >= 0
                        and isinstance(year, str) and len(year) == 4 and year.isdigit()):
                    records.append((year, value))
            if records:
                year, value = max(records, key=lambda record: record[0])
                return f"{value:,} kt CO2 (As of {year})"
        return "Data Unavailable"
    except Exception as e:
        logging.error(f"Error processing global CO2 emissions: {e}")
        return "Data Unavailable"

class GlobalStatsWidget(QWidget):
    """Workers fetch values only; GUI timers own all label updates."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background-color: rgba(0, 0, 0, 150); border-radius: 10px; padding: 10px;")
        layout = QVBoxLayout(self)
        heading = QLabel("Global Stats", self)
        heading.setStyleSheet("font-size: 18px; font-weight: bold; color: white;")
        layout.addWidget(heading)
        self._sources = {
            "US National Debt": fetch_us_debt,
            "Global CO2 Emissions": fetch_global_co2_emissions,
        }
        self.labels = {}
        self._pending = {}
        self._last_good = {}
        for name in self._sources:
            label = QLabel(f"{name}: Fetching...", self)
            label.setTextFormat(Qt.PlainText)
            label.setStyleSheet("font-size: 14px; color: #b0b0b0;")
            self.labels[name] = label
            layout.addWidget(label)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(60000)
        self.refresh_timer.timeout.connect(self.request_refresh)
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(200)
        self.poll_timer.timeout.connect(self.poll_results)

    def showEvent(self, event):
        super().showEvent(event)
        self.poll_results()
        self.request_refresh()
        self.refresh_timer.start()
        self.poll_timer.start()

    def hideEvent(self, event):
        self.refresh_timer.stop()
        self.poll_timer.stop()
        for name, future in list(self._pending.items()):
            if future.cancel():
                self._pending.pop(name)
        # Running requests can finish without referencing any Qt object.
        super().hideEvent(event)

    def request_refresh(self):
        for name, fetch in self._sources.items():
            if name in self._pending:
                continue
            future = run_in_thread(fetch)
            if future is None:
                self._display_result(name, "Data Unavailable")
            else:
                self._pending[name] = future

    def poll_results(self):
        for name, future in list(self._pending.items()):
            if not future.done():
                continue
            del self._pending[name]
            try:
                result = future.result()
            except Exception:
                logging.exception("Global statistic refresh failed: %s", name)
                result = "Data Unavailable"
            self._display_result(name, result)

    def _display_result(self, name, value):
        if isinstance(value, str) and value.strip() and value != "Data Unavailable":
            self._last_good[name] = value
            text = value
        elif name in self._last_good:
            text = self._last_good[name] + " / RETAINED"
        else:
            text = "Data Unavailable"
        self.labels[name].setText(f"{name}: {text}")


def create_global_stats_widget():
    return GlobalStatsWidget()


class WorldClockWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setStyleSheet("background-color: rgba(0, 0, 0, 150); border-radius: 10px; padding: 10px;")
        layout = QVBoxLayout(self)
        heading = QLabel("World Clock", self)
        heading.setStyleSheet("font-size: 18px; font-weight: bold; color: white;")
        layout.addWidget(heading)
        self._zones = {city: timezone(zone) for city, zone in {
            "New York": "America/New_York", "London": "Europe/London",
            "Tokyo": "Asia/Tokyo", "Sydney": "Australia/Sydney", "UTC": "UTC",
        }.items()}
        self.labels = {}
        for city in self._zones:
            label = QLabel(self)
            label.setStyleSheet("font-size: 14px; color: #b0b0b0;")
            self.labels[city] = label
            layout.addWidget(label)
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(1000)
        self.clock_timer.timeout.connect(self.update_time)
        self.update_time()

    def update_time(self):
        now = datetime.now(pytz.utc)
        for city, zone in self._zones.items():
            self.labels[city].setText(f"{city}: {now.astimezone(zone):%Y-%m-%d %H:%M:%S}")

    def showEvent(self, event):
        super().showEvent(event)
        self.update_time()
        self.clock_timer.start()

    def hideEvent(self, event):
        self.clock_timer.stop()
        super().hideEvent(event)


def create_world_clock_widget():
    return WorldClockWidget()
