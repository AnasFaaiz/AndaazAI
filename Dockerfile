FROM python:3.12-slim

COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir . yt-dlp-ejs \
    && useradd --create-home --shell /bin/bash andaazai \
    && mkdir -p /app/.andaazai_work \
    && chown -R andaazai:andaazai /app

USER andaazai

EXPOSE 8000

CMD ["andaazai", "serve", "--host", "0.0.0.0", "--port", "8000", "--yes"]
