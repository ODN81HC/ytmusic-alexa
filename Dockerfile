FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg git && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir \
    flask flask-ask-sdk ask-sdk-core ytmusicapi yt-dlp requests gunicorn && \
    pip install --no-cache-dir --force-reinstall \
    git+https://github.com/wbond/oscrypto.git

COPY app.py /app/app.py