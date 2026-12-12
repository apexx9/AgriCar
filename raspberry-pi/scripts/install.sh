#!/usr/bin/env bash
# One-time setup on the Raspberry Pi. Run from anywhere:
#   bash ~/AgriCar/raspberry-pi/scripts/install.sh          # core only
#   bash ~/AgriCar/raspberry-pi/scripts/install.sh yolo     # + Ultralytics YOLO
#   bash ~/AgriCar/raspberry-pi/scripts/install.sh tflite   # + TFLite runtime
# Add --service to also install and start the systemd service.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HERE"

EXTRA=""
SERVICE=0
for arg in "$@"; do
  case "$arg" in
    yolo|tflite) EXTRA="$arg" ;;
    --service) SERVICE=1 ;;
    *) echo "unknown option: $arg" >&2; exit 1 ;;
  esac
done

echo "==> Creating virtualenv in $HERE/.venv (with system packages for gpiozero/lgpio)"
python3 -m venv --system-site-packages .venv
# shellcheck disable=SC1091
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
if [ -n "$EXTRA" ]; then
  echo "==> Installing detector runtime: $EXTRA"
  pip install -e ".[$EXTRA]"
fi

if [ ! -f config.yaml ]; then
  cp config.example.yaml config.yaml
  echo "==> Created config.yaml - edit camera.url, motor pins and detector before running"
fi

if [ "$SERVICE" = 1 ]; then
  echo "==> Installing systemd service"
  UNIT=/etc/systemd/system/robot-server.service
  sed -e "s|^User=.*|User=$USER|" \
      -e "s|/home/pi/AgriCar/raspberry-pi|$HERE|g" \
      systemd/robot-server.service | sudo tee "$UNIT" >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable --now robot-server
  echo "==> Running. Logs: journalctl -u robot-server -f"
else
  echo "==> Done. Start with:  cd $HERE && . .venv/bin/activate && python -m robot_server"
fi
