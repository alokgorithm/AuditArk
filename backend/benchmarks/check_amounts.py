"""Re-run extraction on cached OCR lines and check total / sub total / tax consistency."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.bill_extractor import BillEngine  # noqa: E402

cache = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
truth = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["receipts"]
show = set(sys.argv[3:])
bad = ok = 0
for name, c in cache.items():
    r = BillEngine.extract(c["lines"], c["full_text"], fields=["grand_total", "sub_total", "total_tax", "vendor_name",
                                                                 "invoice_number", "date"])
    t = truth.get(name, {})
    g, s, x = r["grand_total"], r["sub_total"], r["total_tax"]
    consistent = g is not None and s is not None and x is not None and abs(s + x - g) <= 1.0
    total_ok = t.get("total") is not None and g is not None and abs(g - t["total"]) < 0.01
    flag = "OK " if consistent else "BAD"
    if t.get("total") is not None:
        bad += not consistent
        ok += consistent
    if name in show or (not consistent and t.get("cat") == "phone"):
        print(f"{flag} {name:32} total={g} ({'ok' if total_ok else 'WRONG, truth ' + str(t.get('total'))}) sub={s} tax={x} vendor={r['vendor_name']!r}")
print(f"sub+tax=total on {ok}/{ok + bad} receipts with a known total")
