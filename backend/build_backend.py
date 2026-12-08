"""Build backend into a standalone directory using PyInstaller."""

import PyInstaller.__main__
import shutil
from pathlib import Path


def build():
    dist_path = Path("dist")
    if dist_path.exists():
        shutil.rmtree(dist_path)

    print("Building backend with PyInstaller...")

    # PyInstaller's contrib hook for older torchvision looks for _C / image,
    # whereas torchvision 0.29+ uses _C_stable.pyd / image_stable.pyd + DLLs.
    extra_torchvision_args = ["--collect-binaries=torchvision"]
    try:
        import torchvision
        tv_dir = Path(torchvision.__file__).resolve().parent
        for ext_mod in ("_C", "_C_stable", "image", "image_stable"):
            if list(tv_dir.glob(f"{ext_mod}*.pyd")):
                extra_torchvision_args.append(f"--hidden-import=torchvision.{ext_mod}")
    except Exception:
        extra_torchvision_args.extend([
            "--hidden-import=torchvision._C_stable",
            "--hidden-import=torchvision.image_stable",
        ])

    PyInstaller.__main__.run([
        "main.py",
        "--name=backend",
        "--onedir",
        "--console",
        "--clean",
        "--noconfirm",
        # ── FastAPI + Uvicorn ──
        "--hidden-import=fastapi",
        "--hidden-import=uvicorn",
        "--hidden-import=uvicorn.logging",
        "--hidden-import=uvicorn.loops",
        "--hidden-import=uvicorn.loops.auto",
        "--hidden-import=uvicorn.protocols",
        "--hidden-import=uvicorn.protocols.http",
        "--hidden-import=uvicorn.protocols.http.auto",
        "--hidden-import=uvicorn.protocols.websockets",
        "--hidden-import=uvicorn.protocols.websockets.auto",
        "--hidden-import=uvicorn.lifespan",
        "--hidden-import=uvicorn.lifespan.on",
        "--hidden-import=uvicorn.lifespan.off",
        # ── Multipart / Pydantic ──
        "--hidden-import=multipart",
        "--hidden-import=python_multipart",
        "--hidden-import=pydantic",
        "--hidden-import=pydantic_core",
        # ── OCR (Baseline DocTR + PyTorch CPU) ──
        "--hidden-import=doctr",
        "--hidden-import=doctr.models",
        "--hidden-import=torch",
        "--hidden-import=torchvision",
        "--hidden-import=scipy",
        "--hidden-import=shapely",
        "--hidden-import=pyclipper",
        "--hidden-import=anyascii",
        "--hidden-import=langdetect",
        "--hidden-import=validators",
        "--hidden-import=h5py",
        "--hidden-import=cv2",
        "--hidden-import=numpy",
        "--hidden-import=PIL",
        # ── Reports / exports ──
        "--hidden-import=openpyxl",
        "--hidden-import=reportlab",
        "--hidden-import=reportlab.lib",
        "--hidden-import=reportlab.platypus",
        "--hidden-import=rapidfuzz",
        "--hidden-import=pypdf",
        "--hidden-import=cryptography.hazmat.primitives.asymmetric.ed25519",
        "--hidden-import=cryptography.hazmat.primitives.ciphers.aead",
        # ── Exclude heavy packages NOT needed ──
        "--exclude-module=torchaudio",
        "--exclude-module=pygame",
        "--exclude-module=pandas",
        "--exclude-module=pyarrow",
        "--exclude-module=numba",
        "--exclude-module=llvmlite",
        # ── PyTorch imports unittest.mock internally, so keep unittest bundled ──
        "--hidden-import=unittest",
        "--hidden-import=unittest.mock",
        # ── Exclude database/GUI bloat ──
        "--exclude-module=psycopg",
        "--exclude-module=psycopg_binary",
        "--exclude-module=psycopg2",
        "--exclude-module=matplotlib",
        "--exclude-module=IPython",
        "--exclude-module=jupyter",
        "--exclude-module=notebook",
        "--exclude-module=imageio_ffmpeg",
        "--exclude-module=tkinter",
        "--exclude-module=test",
        # ── Collect DocTR & torchvision native extensions/binaries ──
        "--collect-all=doctr",
        *extra_torchvision_args,
        # ── PDF support: pypdfium2 + its bundled pdfium.dll ──
        "--collect-all=pypdfium2",
        "--collect-all=pypdfium2_raw",
        # ── Include our source modules + bundled assets/doctr_cache ──
        "--add-data=config.py:.",
        "--add-data=database:database",
        "--add-data=models:models",
        "--add-data=routes:routes",
        "--add-data=services:services",
        "--add-data=assets:assets",
    ])

    print(f"Backend built successfully at {dist_path / 'backend'}!")


if __name__ == "__main__":
    build()
