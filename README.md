# F1 Settlement Tool (Binder-ready)

One-click Binder launch to run a Streamlit app that OCRs F1 session screenshots and generates an Excel of market settlements.

## Launch
Use a Binder badge linking to your repo (replace `<user>/<repo>`):

[![Binder](https://mybinder.org/badge_logo.svg)](https://mybinder.org/v2/gh/<user>/<repo>/HEAD?urlpath=proxy/8501/)

This works because we provide an executable `start` script that Binder uses to start the server, and we proxy Streamlit on port 8501.

## Repo layout
- `app.py` — Streamlit app
- `requirements.txt` — Python deps
- `apt.txt` — OS deps (installs `tesseract-ocr` for pytesseract)
- `runtime.txt` — Python version pin
- `start` — launch script (executable) used by Binder
- `sample_roster.csv` — Driver→Team sample

## Development
Run locally:
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

