FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    DISPLAY=:99

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      chromium fonts-liberation xvfb x11vnc fluxbox novnc websockify scrot \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY flash flash
COPY entrypoint.sh .
RUN useradd -m -u 1000 flash \
 && mkdir -p -m 1777 /tmp/.X11-unix \
 && mkdir -p /data && chown flash /data && chmod 755 entrypoint.sh

USER flash
EXPOSE 6080
ENTRYPOINT ["./entrypoint.sh"]
