# StreamPulse

**StreamPulse** is a dynamic real-time news feed and data display application that brings live updates, stock prices, global statistics, and more to your screen. Designed for streamers, news enthusiasts, and finance trackers, it’s perfect for displaying on streams or using as a live dashboard. 

## Key Features

- **Live News Updates**: Automatically pulls news from a wide variety of sources and displays them in a modern, intuitive layout.
- **Stock Price Tracker**: Provides real-time stock updates with price changes using reliable financial sources.
- **Sentiment Analysis**: Uses AI models locally (via Ollama) to analyze the tone of each news story.
- **World Stats**: Keeps track of global data like CO2 emissions, U.S. national debt, and other vital statistics.
- **Enhanced Visuals**: Features like animated loading screens, transparent backgrounds, and smooth transitions make StreamPulse visually engaging.
- **Easy Setup**: Can be run locally or using Docker for a smooth, quick setup, with customizable feeds and layouts.

---

## Table of Contents

1. [Getting Started](#getting-started)
2. [Setting Up with Docker](#setting-up-with-docker)
3. [Using a Virtual Environment](#using-a-virtual-environment)
4. [Running the Application](#running-the-application)
5. [How StreamPulse Works](#how-streampulse-works)
6. [Folder Overview](#folder-overview)
7. [Contributing](#contributing)
8. [License](#license)

---

## Getting Started

You can run StreamPulse in two easy ways:

1. **Using Docker**: A containerized solution for quickly getting up and running without manual setup.
2. **Using Python**: A more hands-on approach using Python, with setup options for virtual environments.

Both options are quick and simple, so choose the one that suits you best.

### What You’ll Need

- **Python 3.11 or 3.12** (if not using Docker)
- **Docker** (for containerized deployment)
- **Ollama**: Required for sentiment analysis. Make sure it's running locally. Check out [Ollama's official site](https://ollama.com/) for details.

---

## Setting Up with Docker

Docker makes it easy to run StreamPulse without needing to install any dependencies.

### Linux X11 desktop

StreamPulse is a Qt desktop application, not an HTTP service. The image requires
a display server for visible rendering. For local Windows/macOS desktop use,
prefer the native Python installation below.

Build:

```bash
docker build -t stream-pulse .
```

On a Linux X11 session with a readable Xauthority file, run as your desktop
user (no blanket X server access grants):

```bash
docker run --rm -it \
  --user "$(id -u):$(id -g)" \
  -e DISPLAY -e XAUTHORITY=/tmp/stream-xauth -e HOME=/tmp \
  -e STREAMPULSE_CACHE_DIR=/tmp/streampulse-cache \
  -v /tmp/.X11-unix:/tmp/.X11-unix:ro \
  -v "${XAUTHORITY:-$HOME/.Xauthority}:/tmp/stream-xauth:ro" \
  stream-pulse
```

This is intended for a trusted local container. It does not configure audio
forwarding or OBS. Native installation is recommended for live narration.
An offscreen smoke check is available in CI, but offscreen mode does not
produce a visible broadcast window.


---

## Using a Virtual Environment

For those who prefer running StreamPulse directly on their machine, follow these steps.

### For Linux/Mac Users:

1. **Run the Setup Script**:
   In the terminal, navigate to the project folder and run:
   ```bash
   ./setup.sh
   ```

2. **Activate the Environment**:
   The setup script will take care of creating the environment and installing dependencies.

### For Windows Users:

1. **Run the Setup Script**:
   Open a command prompt and run:
   ```cmd
   setup.bat
   ```

2. **Activate the Environment**:
   The setup script will handle everything, and the application will be ready to run.

---

## Running the Application

The setup scripts create a virtual environment and launch the app from the repository directory. The dependency list contains direct runtime requirements with compatible version ranges; it is not an exact lockfile. Optionally set `ALPHA_VANTAGE_API_KEY` in the environment for stock quotes. Without it, the app uses Yahoo Finance. Set `STREAMPULSE_CACHE_DIR` to override the image cache directory. The managed PNG cache targets at most 512 entries and 128 MiB, evicting least recently used entries on image access. Image downloads are limited to 5 MiB by default and decoded source images to 16 million pixels; invalid images use the default artwork. Cache write failures do not prevent displaying successfully downloaded images.

Once set up (either with Docker or Python), the application will automatically start fetching and displaying news, stock prices, and stats. To customize which feeds are displayed, simply edit the configuration files in the `src/ui` folder.

To start the app, just run:

```bash
python src/main.py
```

---

## AI narration configuration

StreamPulse defaults to a local Ollama server at `http://localhost:11434`.
Set `OLLAMA_HOST` to a trusted Ollama server URL and optionally set
`STREAMPULSE_OLLAMA_MODEL` to an installed model name. If the configured model
is unavailable, StreamPulse uses the first model returned by the server.

Analysis is labeled as AI-generated, not verified reporting. Unavailable models
or failed requests do not generate spoken error messages. The news cards can
continue rotating independently of analysis and narration. The narration
worker uses the operating system's speech engine; audio requires a working
speech backend.

To run the focused offline narration regression suite after installing
`aiohttp`, `PyQt5` and `pyttsx3`:

```bash
python -m unittest discover -s src/tests -p test_sentiment.py -v
```

Use `PYTHONPATH=src` (or set it in your shell) for direct test discovery.

## How StreamPulse Works

- **News**: Automatically fetches stories from configured RSS feeds and presents them in real-time.
- **Stock Prices**: Continuously updates stock prices from popular sources, displaying them in an animated ticker.
- **Sentiment Analysis**: Uses AI to assess whether news stories are positive, negative, or neutral.
- **World Data**: Displays real-time global statistics, including CO2 levels and U.S. national debt, updated regularly.

StreamPulse also features an animated loading screen that makes the data fetching process more engaging while it prepares the main interface.

---

## Folder Overview

Here's an overview of the project structure:

```
StreamPulse/
├── Dockerfile                  # Configuration for Docker setup
├── setup.sh                    # Linux/Mac setup script
├── setup.bat                   # Windows setup script
├── requirements.txt            # List of Python dependencies
├── src/                        # Application code
│   ├── api/                    # Modules for fetching data (news, stock prices)
│   ├── ui/                     # User interface components and layout controls
│   ├── utils/                  # Utility functions for background tasks
│   ├── main.py                 # Main application script
│   └── tests/                  # Unit tests for core features
└── README.md                   # This documentation
```

---

## Contributing

We welcome contributions! Whether you have suggestions for new features, want to help fix bugs, or improve the design, feel free to contribute. You can start by opening an issue or submitting a pull request on GitHub.

---

## License

StreamPulse is open-source software, licensed under the MIT License. This means you are free to use, modify, and distribute it, as long as you retain the original license.

## Continuous operation

RSS feeds refresh every five minutes and market snapshots every fifteen minutes by default. Set `STREAMPULSE_RSS_REFRESH_SECONDS` or `STREAMPULSE_MARKET_REFRESH_SECONDS` to change these intervals (30–86400 seconds). Set `STREAMPULSE_AUTO_REFRESH=0` to disable automatic refresh. Failed RSS sources retain their last received headlines, labeled as retained when cards rotate. Unavailable market quotes show N/A and may be delayed. New headlines are prioritized at the next card rotation.

### Featured headline lower third

The news desk features an attributed headline during AI analysis and narration, and updates the featured category during ordinary card rotation when narration is idle. The lower third labels stories as recently published only when a timezone-aware source timestamp is within the previous hour; this does not establish breaking-news significance. Retained feed content is explicitly marked. Set `STREAMPULSE_REDUCED_MOTION=1` to disable the short fade transition. The existing `STREAMPULSE_BRAND` variable sets the channel title.

### Optional local health heartbeat

Set `STREAMPULSE_HEALTH_FILE` to an absolute path in an existing, writable local directory (for example, `C:\\StreamPulse\\health.json` on Windows or `/tmp/streampulse-health.json` on Linux). StreamPulse writes a small JSON snapshot at main-window startup, every 10 seconds on the Qt event loop, and on orderly window close. The file is disabled by default; it includes process ID, sequence, UTC heartbeat, uptime, RSS availability counts, market availability, completed refresh times, AI activity/result and speech queue activity. No headlines, feed URLs, tokens or credentials are included. Use one file per instance; keep it on a local disk, not a slow network share. A failed write leaves the previous snapshot intact and later timer ticks retry. A stale heartbeat can indicate a frozen or exited GUI; a recent heartbeat does not prove that OBS is broadcasting or that speech is audible. Refresh timestamps indicate completion, not that every source succeeded. This is telemetry only; no automatic restart is performed.

### RSS catalog and source rotation

The default catalog now includes 82 configured feed URLs across the existing six news categories, including additional international reporting, financial releases, gaming publishers, science, health, climate and entertainment coverage. Entries from each feed are interleaved within a category, preserving feed order and attribution, with a maximum of 25 unique stories per feed in the rotation pool. The existing six-request concurrency limit remains in place. Catalog additions are based on publisher RSS directories and published feed listings; reachability, publication freshness, and individual publisher redistribution rights must be verified before production broadcast. A configured URL is not evidence of a currently working feed. Source attribution does not imply independent verification or permission to redistribute content. Official corporate and government feeds are primary statements, not independent reporting.
