"""Run one OCR pipeline over a folder of receipts and save what it extracted.

Pipelines:
  rapid   AuditArk today: RapidOCR + AuditArk BillEngine rules
          (run with the AuditArk venv)
  doctr   Doctr (db_mobilenet_v3_large + crnn_vgg16_bn) via D:/DATAset/rapidH.py, producing
          two result sets from the same OCR text:
            doctr_rapidh   rapidH.py's own field rules
            doctr_auditark AuditArk BillEngine rules
          (run with the D:/DATAset venv, which has python-doctr + torch)

Usage:
  python run_ocr.py rapid --images D:/DATAset/images --out results
  python run_ocr.py doctr --images D:/DATAset/images --out results --rapidh D:/DATAset
"""

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def _images(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS)


def _pick(fields: dict) -> dict:
    return {
        "vendor": fields.get("vendor_name"),
        "date": fields.get("date"),
        "total": fields.get("grand_total"),
        "invoice_no": fields.get("invoice_number"),
    }


def run_rapid(images: list[Path]) -> dict:
    from services.bill_extractor import BillEngine, ALL_FIELD_NAMES

    t0 = time.perf_counter()
    engine = BillEngine()
    engine.ocr(images[0])  # warm-up so model loading isn't counted per image
    load_s = time.perf_counter() - t0

    results = {}
    for img in images:
        start = time.perf_counter()
        try:
            lines, text, _conf = engine.ocr(img)
            fields = engine.extract(lines, text, fields=ALL_FIELD_NAMES)
            results[img.name] = {**_pick(fields), "lines": len(lines)}
        except Exception as e:
            results[img.name] = {"error": str(e)}
        results[img.name]["seconds"] = round(time.perf_counter() - start, 3)
        print(f"  {img.name}: {results[img.name].get('total')}  ({results[img.name]['seconds']}s)")
    return {"rapid_auditark": {"load_seconds": round(load_s, 2), "results": results}}


def run_doctr(images: list[Path], rapidh_dir: Path) -> dict:
    sys.path.insert(0, str(rapidh_dir))
    import rapidH
    from services.bill_extractor import BillEngine, ALL_FIELD_NAMES

    # extract() doesn't touch the RapidOCR model, so skip __init__ (which would load it).
    auditark_rules = BillEngine.__new__(BillEngine)

    t0 = time.perf_counter()
    engine = rapidH.load_ocr_model()
    rapidH.extract_text_from_image(engine, images[0], verbose=False)  # warm-up
    load_s = time.perf_counter() - t0

    own, hybrid = {}, {}
    for img in images:
        start = time.perf_counter()
        try:
            lines, text = rapidH.extract_text_from_image(engine, img, verbose=False)
            ocr_s = time.perf_counter() - start
            own[img.name] = {**_pick(rapidH.extract_fields(lines, text)), "lines": len(lines)}
            hybrid[img.name] = {**_pick(auditark_rules.extract(lines, text, fields=ALL_FIELD_NAMES)),
                                "lines": len(lines)}
        except Exception as e:
            ocr_s = time.perf_counter() - start
            own[img.name] = {"error": str(e)}
            hybrid[img.name] = {"error": str(e)}
        own[img.name]["seconds"] = hybrid[img.name]["seconds"] = round(ocr_s, 3)
        print(f"  {img.name}: {own[img.name].get('total')} / {hybrid[img.name].get('total')}  ({round(ocr_s, 2)}s)")
    return {
        "doctr_rapidh": {"load_seconds": round(load_s, 2), "results": own},
        "doctr_auditark": {"load_seconds": round(load_s, 2), "results": hybrid},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pipeline", choices=["rapid", "doctr"])
    ap.add_argument("--images", required=True, type=Path)
    ap.add_argument("--out", default=Path(__file__).parent / "results", type=Path)
    ap.add_argument("--rapidh", default=Path("D:/DATAset"), type=Path)
    ap.add_argument("--suffix", default="", help="appended to result names, e.g. _fixed")
    args = ap.parse_args()

    images = _images(args.images)
    print(f"{len(images)} images, pipeline={args.pipeline}")
    out = run_rapid(images) if args.pipeline == "rapid" else run_doctr(images, args.rapidh)

    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in out.items():
        path = args.out / f"{name}{args.suffix}.json"
        path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
