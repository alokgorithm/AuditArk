"""AuditArk license keys — for the developer only. Never ship this file or the private key.

  python tools/license_tool.py init
      Create your signing key (once). The private key goes to %USERPROFILE%\\.auditark\\
      and the public key is written into backend/services/license_service.py.
      BACK UP the private key file offline (e.g. a pen drive). If it is lost you can't
      issue keys that existing installs accept; if it leaks, anyone can make keys.

  python tools/license_tool.py issue --name "NIT Kurukshetra Hostel 2" --plan pilot --days 365
      Make a key. Options: --email, --plan (personal/professional/firm/institution/pilot),
      --days N or --expires YYYY-MM-DD or --perpetual, --machine XXXX-XXXX-XXXX-XXXX
      (locks the key to one PC; the customer finds it in Settings → License).
      Every key issued is logged to %USERPROFILE%\\.auditark\\issued_licenses.csv.

  python tools/license_tool.py verify AK1....
      Show what a key contains and whether it is genuine.
"""

import argparse
import base64
import csv
import json
import re
import secrets
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HOME = Path.home() / ".auditark"
PRIVATE_KEY = HOME / "license_signing_key.pem"
LEDGER = HOME / "issued_licenses.csv"
SERVICE = Path(__file__).resolve().parents[1] / "backend" / "services" / "license_service.py"
PLANS = ("personal", "professional", "firm", "institution", "pilot")

sys.path.insert(0, str(SERVICE.parents[1]))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _public_b64(private: Ed25519PrivateKey) -> str:
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _b64(raw)


def _load_private() -> Ed25519PrivateKey:
    if not PRIVATE_KEY.is_file():
        sys.exit(f"No signing key at {PRIVATE_KEY}. Run:  python tools/license_tool.py init")
    return serialization.load_pem_private_key(PRIVATE_KEY.read_bytes(), password=None)


def cmd_init(_args):
    if PRIVATE_KEY.exists():
        sys.exit(f"A signing key already exists at {PRIVATE_KEY} — refusing to overwrite it.\n"
                 "Replacing it would make every key you have issued stop working.")
    HOME.mkdir(parents=True, exist_ok=True)
    private = Ed25519PrivateKey.generate()
    PRIVATE_KEY.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
    public = _public_b64(private)
    text = SERVICE.read_text(encoding="utf-8")
    text = re.sub(r'^PUBLIC_KEY_B64 = ".*"$', f'PUBLIC_KEY_B64 = "{public}"', text, count=1, flags=re.M)
    SERVICE.write_text(text, encoding="utf-8")
    print(f"Private key saved to: {PRIVATE_KEY}")
    print(f"Public key written into: {SERVICE}")
    print("\nIMPORTANT: copy the private key file to a pen drive or other offline place now.")
    print("Never commit it to Git or send it to anyone.")


def cmd_issue(args):
    private = _load_private()
    import services.license_service as ls
    if _public_b64(private) != ls.PUBLIC_KEY_B64:
        sys.exit("Your signing key does not match the public key in license_service.py — keys would be rejected.")
    today = date.today()
    if args.perpetual:
        expires = None
    elif args.expires:
        expires = date.fromisoformat(args.expires).isoformat()
    else:
        expires = (today + timedelta(days=args.days)).isoformat()
    if args.machine and not re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", args.machine.upper()):
        sys.exit("Machine ID looks wrong — it is shown in AuditArk under Settings → License, like 1A2B-3C4D-5E6F-7A8B")
    payload = {
        "v": 1,
        "id": f"AK-{today:%Y%m%d}-{secrets.token_hex(3).upper()}",
        "name": args.name.strip(),
        "email": (args.email or "").strip() or None,
        "plan": args.plan,
        "issued": today.isoformat(),
        "expires": expires,
        "machine": args.machine.upper() if args.machine else None,
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    key = f"{ls.PREFIX}.{_b64(body)}.{_b64(private.sign(body))}"
    ls.parse_key(key)  # self-check with the same code the app uses

    HOME.mkdir(parents=True, exist_ok=True)
    new = not LEDGER.exists()
    with LEDGER.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["issued_at", "id", "name", "email", "plan", "expires", "machine", "key"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), payload["id"], payload["name"],
                    payload.get("email", ""), payload["plan"], expires or "never", payload.get("machine", ""), key])

    print(f"License for {payload['name']}  ({payload['plan']}, "
          f"{'no expiry' if not expires else 'valid until ' + expires}"
          f"{', locked to ' + payload['machine'] if payload.get('machine') else ''})\n")
    print(key)
    print(f"\nLogged to {LEDGER}")


def cmd_verify(args):
    import services.license_service as ls
    try:
        payload = ls.parse_key(args.key)
    except ls.LicenseError as e:
        sys.exit(f"NOT VALID: {e}")
    print("Genuine AuditArk key:")
    for k, v in payload.items():
        print(f"  {k:8} {v}")


def main():
    ap = argparse.ArgumentParser(description="AuditArk license keys (developer tool)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create your signing key (once)")
    issue = sub.add_parser("issue", help="make a license key")
    issue.add_argument("--name", required=True, help="customer / institution name shown in the app")
    issue.add_argument("--email")
    issue.add_argument("--plan", choices=PLANS, default="personal")
    when = issue.add_mutually_exclusive_group()
    when.add_argument("--days", type=int, default=365)
    when.add_argument("--expires", help="YYYY-MM-DD")
    when.add_argument("--perpetual", action="store_true", help="never expires")
    issue.add_argument("--machine", help="lock to one PC (Machine ID from Settings → License)")
    verify = sub.add_parser("verify", help="check a key")
    verify.add_argument("key")
    args = ap.parse_args()
    {"init": cmd_init, "issue": cmd_issue, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    main()
