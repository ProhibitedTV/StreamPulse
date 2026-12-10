FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libegl1 libglib2.0-0 libxkbcommon-x11-0 \
    libfontconfig1 libfreetype6 libx11-6 libx11-xcb1 libxext6 libxrender1 \
    libsm6 libice6 libxi6 libxcb-shm0 libxcb-randr0 libxcb-shape0 fonts-dejavu-core \
    libxcb-xinerama0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
    libxcb-keysyms1 libxcb-render-util0 libxcb-xkb1 libdbus-1-3 \
    espeak-ng libespeak1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
# Fail the build with the exact missing shared library instead of a Qt abort.
RUN python -c 'from PyQt5.QtCore import QLibraryInfo; print(QLibraryInfo.location(QLibraryInfo.PluginsPath))' > /tmp/qt-plugins \
    && for plugin in libqoffscreen.so libqxcb.so; do \
         ldd "$(cat /tmp/qt-plugins)/platforms/$plugin" > /tmp/qt-ldd; \
         cat /tmp/qt-ldd; \
         if grep -q "not found" /tmp/qt-ldd; then exit 1; fi; \
       done \
    && rm /tmp/qt-plugins /tmp/qt-ldd
RUN useradd --create-home appuser
COPY --chown=appuser:appuser src ./src
COPY --chown=appuser:appuser images ./images
USER appuser
ENV STREAMPULSE_CACHE_DIR=/home/appuser/.cache/streampulse
CMD ["python", "src/main.py"]
