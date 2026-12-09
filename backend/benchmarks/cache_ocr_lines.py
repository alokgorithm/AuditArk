"""OCR every image in a folder once and cache the text lines (for fast rule iteration).

Usage: python cache_ocr_lines.py D:/DATAset/images results/ocr_lines_images.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.ocr_service import _get_bill_engine  # noqa: E402

folder, out = Path(sys.argv[1]), Path(sys.argv[2])
engine = _get_bill_engine()
cache = {}
for img in sorted(p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}):
    lines, full_text, conf = engine.ocr(str(img))
    cache[img.name] = {"lines": lines, "full_text": full_text}
    print(img.name, len(lines), flush=True)
out.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
