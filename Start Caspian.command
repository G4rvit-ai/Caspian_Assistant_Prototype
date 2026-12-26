#!/bin/bash

cd "$(dirname "$0")" || exit 1

if [ ! -x "./venv/bin/python" ]; then
    echo "Caspian's virtual environment was not found at ./venv/bin/python."
    echo "Create the venv and install the project requirements first."
    read -r -p "Press Return to close this window..."
    exit 1
fi

./venv/bin/python main.py
status=$?

echo
read -r -p "Caspian has stopped (exit code $status). Press Return to close..."
exit "$status"
