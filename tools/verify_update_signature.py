"""Check an installer's .sig against the updater public key in tauri.conf.json (developer tool).

Tauri update signatures are minisign signatures (base64-wrapped). This repeats the
check installed apps do before installing, so a bad signature is caught before publishing.

  python tools/verify_update_signature.py path/to/AuditArk_2.1.1_x64-setup.exe
"""

import base64
import hashlib
import json
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

CONF = Path(__file__).resolve().parents[1] / "frontend" / "src-tauri" / "tauri.conf.json"


def _payload_line(text: str) -> bytes:
    lines = [l for l in text.splitlines() if l.strip()]
    return base64.b64decode(lines[1])


def verify(installer: Path) -> str:
    pub_text = base64.b64decode(json.loads(CONF.read_text(encoding="utf-8"))["plugins"]["updater"]["pubkey"]).decode()
    pub = _payload_line(pub_text)                      # "Ed" + key id (8) + public key (32)
    sig_text = base64.b64decode(installer.with_name(installer.name + ".sig").read_text().strip()).decode()
    lines = [l for l in sig_text.splitlines() if l.strip()]
    sig = base64.b64decode(lines[1])                   # algorithm (2) + key id (8) + signature (64)
    trusted_comment = lines[2].split("trusted comment: ", 1)[1]
    global_sig = base64.b64decode(lines[3])
    if sig[2:10] != pub[2:10]:
        raise ValueError("signed with a different key than the one in tauri.conf.json")
    key = Ed25519PublicKey.from_public_bytes(pub[10:42])
    data = installer.read_bytes()
    message = hashlib.blake2b(data, digest_size=64).digest() if sig[:2] == b"ED" else data
    key.verify(sig[10:74], message)
    key.verify(global_sig, sig[10:74] + trusted_comment.encode())
    return trusted_comment


if __name__ == "__main__":
    path = Path(sys.argv[1])
    try:
        print("Signature OK -", verify(path))
    except (InvalidSignature, ValueError, IndexError) as e:
        sys.exit(f"SIGNATURE INVALID: {e or 'does not match the file'}")
