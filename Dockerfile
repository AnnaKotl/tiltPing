FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
WORKDIR /app
COPY requirements.txt .
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata curl gosu ca-certificates libatomic1 \
    && pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps firefox \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 scanner
COPY scheduled.py monitor.py sites.py batch.py cloud.py subscriptions.py pilot.py menu.py searches.py start.sh ./
RUN chmod 755 /app/start.sh && chmod 644 /app/*.py \
    && gosu scanner python -c "import cloud, pilot, subscriptions"
CMD ["/app/start.sh"]
