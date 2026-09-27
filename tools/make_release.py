"""Ship a new AuditArk version through the auto-updater (developer tool).

Installed apps check
  https://github.com/alokgorithm/auditark-releases/releases/latest/download/latest.json
and, when it names a newer version, download that signed installer.

  1. python tools/make_release.py bump 2.1.1
        Sets the version in tauri.conf.json and Cargo.toml.
  2. powershell -File build_app.ps1
        Builds the installer and its .sig signature (needs %USERPROFILE%\\.auditark\\tauri_updater.key).
  3. python tools/make_release.py prepare --notes "Fixed tax on GST bills; new Excel templates"
        Collects installer + latest.json into release/v2.1.1/ and checks the signature file.
  4. python tools/make_release.py publish
        Uploads them as GitHub release v2.1.1 (asks before uploading). Every installed copy
        offers the update the next time it checks.

  python tools/make_release.py setup-repo   creates the public releases-only repo (once).
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONF = ROOT / "frontend" / "src-tauri" / "tauri.conf.json"
CARGO = ROOT / "frontend" / "src-tauri" / "Cargo.toml"
NSIS = ROOT / "frontend" / "src-tauri" / "target" / "release" / "bundle" / "nsis"
RELEASES = ROOT / "release"
REPO = "alokgorithm/auditark-releases"


def version() -> str:
    return json.loads(CONF.read_text(encoding="utf-8"))["version"]


def cmd_bump(args):
    new = args.version
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        sys.exit("Version must look like 2.1.1")
    old = version()
    if tuple(map(int, new.split("."))) <= tuple(map(int, old.split("."))):
        sys.exit(f"{new} is not newer than the current {old}; installed apps would ignore it.")
    conf = json.loads(CONF.read_text(encoding="utf-8"))
    conf["version"] = new
    CONF.write_text(json.dumps(conf, indent=2) + "\n", encoding="utf-8")
    cargo = CARGO.read_text(encoding="utf-8")
    cargo = re.sub(r'(?m)^(version\s*=\s*)"[^"]+"', rf'\g<1>"{new}"', cargo, count=1)
    CARGO.write_text(cargo, encoding="utf-8")
    print(f"Version {old} -> {new}. Now run:  powershell -File build_app.ps1")


def cmd_prepare(args):
    v = version()
    installer = NSIS / f"AuditArk_{v}_x64-setup.exe"
    sig = installer.with_name(installer.name + ".sig")
    if not installer.is_file():
        sys.exit(f"No installer for {v} at {installer}. Build first.")
    if not sig.is_file():
        sys.exit(f"No signature {sig.name}. Was the build run with the updater key present?")
    sys.path.insert(0, str(Path(__file__).parent))
    from verify_update_signature import verify
    try:
        verify(installer)  # the same check installed apps make before installing
    except Exception as e:
        sys.exit(f"The update signature does not verify ({e}); installed apps would refuse this update.")
    out = RELEASES / f"v{v}"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(installer, out / installer.name)
    shutil.copy2(sig, out / sig.name)
    manifest = {
        "version": v,
        "notes": args.notes or f"AuditArk {v}",
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": sig.read_text(encoding="utf-8").strip(),
                "url": f"https://github.com/{REPO}/releases/download/v{v}/{installer.name}",
            }
        },
    }
    (out / "latest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Release files ready in {out}:")
    for f in sorted(out.iterdir()):
        print(f"  {f.name}  ({f.stat().st_size / 1_048_576:.1f} MB)")
    print("Next:  python tools/make_release.py publish")


def _gh(*args, check=True):
    return subprocess.run(["gh", *args], check=check, text=True, capture_output=True)


def cmd_setup_repo(_args):
    if _gh("repo", "view", REPO, check=False).returncode == 0:
        print(f"{REPO} already exists.")
        return
    _gh("repo", "create", REPO, "--public",
        "--description", "AuditArk installers and update feed (no source code)")
    # GitHub refuses releases on an empty repository, so give it a README.
    import base64
    readme = ("# AuditArk releases\n\nInstallers and the update feed for AuditArk. "
              "Download the latest installer from Releases. This repository contains no source code.\n")
    _gh("api", "-X", "PUT", f"repos/{REPO}/contents/README.md", "-f", "message=Add README",
        "-f", f"content={base64.b64encode(readme.encode()).decode()}")
    print(f"Created https://github.com/{REPO}")


def cmd_publish(args):
    v = version()
    out = RELEASES / f"v{v}"
    files = [out / f"AuditArk_{v}_x64-setup.exe", out / f"AuditArk_{v}_x64-setup.exe.sig", out / "latest.json"]
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        sys.exit(f"Missing {', '.join(missing)} — run  prepare  first.")
    notes = json.loads(files[2].read_text(encoding="utf-8"))["notes"]
    if not args.yes:
        answer = input(f"Publish AuditArk {v} to https://github.com/{REPO} for every installed copy? [y/N] ")
        if answer.strip().lower() != "y":
            sys.exit("Cancelled.")
    _gh("release", "create", f"v{v}", *map(str, files), "--repo", REPO, "--title", f"AuditArk {v}",
        "--notes", notes, "--latest")
    print(f"Published: https://github.com/{REPO}/releases/tag/v{v}")


def main():
    ap = argparse.ArgumentParser(description="AuditArk releases (developer tool)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bump")
    b.add_argument("version")
    p = sub.add_parser("prepare")
    p.add_argument("--notes", help="what's new (shown in the app's update banner)")
    sub.add_parser("setup-repo")
    pub = sub.add_parser("publish")
    pub.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = ap.parse_args()
    {"bump": cmd_bump, "prepare": cmd_prepare, "setup-repo": cmd_setup_repo, "publish": cmd_publish}[args.cmd](args)


if __name__ == "__main__":
    main()
