#!/bin/bash
source .venv/bin/activate
export FLASK_APP=main.py
flask run --port=8081
