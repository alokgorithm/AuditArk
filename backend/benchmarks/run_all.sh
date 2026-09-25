#!/usr/bin/env bash
# Runs every pipeline one at a time (never in parallel, so timings are comparable).
# Usage: bash run_all.sh [suffix]    e.g. suffix "_fixed" after changing extraction rules
set -e
cd "$(dirname "$0")"
AUDITARK_PY=../../.venv/Scripts/python.exe
DOCTR_PY=/d/DATAset/.venv/Scripts/python.exe
SUFFIX="${1:-}"
export PYTHONUNBUFFERED=1
for set in images:results handwritten:results_hw; do
  src="D:/DATAset/${set%%:*}"; out="${set##*:}"
  echo "== RapidOCR  $src"; $AUDITARK_PY run_ocr.py rapid --images "$src" --out "$out" --suffix "$SUFFIX" > "$out/rapid$SUFFIX.log" 2>&1
  if [ "${SKIP_DOCTR:-}" != "1" ]; then
    echo "== Doctr     $src"; $DOCTR_PY run_ocr.py doctr --images "$src" --out "$out" --suffix "$SUFFIX" > "$out/doctr$SUFFIX.log" 2>&1
  fi
done
echo DONE
