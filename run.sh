#!/usr/bin/env bash

cd ~/docs/Bluetui
exec kitty \
    --title Bluetui \
    ~/venv/bin/python app.py
