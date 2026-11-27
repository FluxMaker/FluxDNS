#!/usr/bin/env sh
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Первый запуск: скачиваю нужные компоненты..."
  python3 -m venv .venv && .venv/bin/pip install --quiet -r requirements.txt || {
    rm -rf .venv
    echo "Не удалось установить компоненты. На Linux может понадобиться: sudo apt install python3-venv python3-tk"
    exit 1
  }
fi
exec .venv/bin/python deepdns.py
