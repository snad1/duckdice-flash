#!/bin/sh
set -eu
: "${VNC_PASSWORD:?VNC_PASSWORD is required}"

rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1440x900x24 -nolisten tcp &
sleep 1
fluxbox >/dev/null 2>&1 &
x11vnc -storepasswd "$VNC_PASSWORD" /tmp/vncpass >/dev/null
x11vnc -display :99 -rfbauth /tmp/vncpass -localhost -forever -shared -quiet -rfbport 5900 &
websockify --web /usr/share/novnc 6080 localhost:5900 >/dev/null 2>&1 &

(
  while true; do
    rm -f /data/profile/SingletonLock
    chromium --user-data-dir=/data/profile --no-first-run --no-default-browser-check --no-sandbox \
      --start-maximized ${CHROMIUM_FLAGS:-} "https://duckdice.io/dice?mode=flash" >/dev/null 2>&1 || true
    sleep 3
  done
) &

exec python -m flash.watcher
