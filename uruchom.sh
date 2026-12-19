#!/bin/sh
# Udostępnia aplikację odpytującą w sieci szkolnej na porcie 8502.
cd "$(dirname "$0")" || exit 1
echo "Adres dla uczniów: http://$(ipconfig getifaddr en0):8502"
exec .venv/bin/streamlit run odpytywanie.py --server.address 0.0.0.0 --server.port 8502 \
  --server.maxUploadSize 20 --client.showErrorDetails none --client.toolbarMode minimal
