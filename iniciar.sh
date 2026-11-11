#!/bin/sh
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install -q --upgrade -r requirements.txt
echo "Abra http://127.0.0.1:5000 no navegador"
python app.py
