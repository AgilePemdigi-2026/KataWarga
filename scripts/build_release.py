#!/usr/bin/env python
"""
Pembuat dan pemverifikasi arsip rilis bersih KataWarga (Issue #57 / KW-13).

Menggunakan `git archive` sehingga direktori lokal (.venv, db.sqlite3, .env, logs, cache)
tidak pernah terbawa, lalu memverifikasi seluruh entri arsip dan mencetak checksum SHA-256.

Contoh:
    python scripts/build_release.py
    python scripts/build_release.py --ref main --output dist/katawarga-v1.zip
    python scripts/build_release.py --verify dist/katawarga-v1.zip
"""
import argparse
import hashlib
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

POLA_TERLARANG_DIR = (
    ".venv/",
    "venv/",
    "env/",
    "node_modules/",
    "__pycache__/",
    "staticfiles/",
    ".git/",
)
POLA_TERLARANG_FILE = (
    ".env",
    "db.sqlite3",
    "db.sqlite3-journal",
)
EKSTENSI_TERLARANG = (
    ".log",
    ".pyc",
    ".pyo",
    ".pt",
    ".pth",
    ".bin",
    ".safetensors",
    ".onnx",
    ".h5",
)


def periksa_entri_terlarang(daftar_nama):
    """Kembalikan daftar nama entri arsip yang melanggar aturan kebersihan rilis (KW-13)."""
    pelanggaran = []
    for raw in daftar_nama:
        norm = raw.replace("\\", "/")
        # Hapus prefix folder root arsip (mis. "KataWarga/") bila ada
        bagian = norm.split("/", 1)
        rel = bagian[1] if len(bagian) > 1 and bagian[0] else norm
        rel_lower = rel.lower()
        nama_file = Path(rel_lower).name

        if any(seg in rel_lower for seg in POLA_TERLARANG_DIR) or any(
            rel_lower.startswith(seg) for seg in POLA_TERLARANG_DIR
        ):
            pelanggaran.append(raw)
            continue

        if nama_file in POLA_TERLARANG_FILE or (
            nama_file.startswith(".env.") and nama_file != ".env.example"
        ):
            pelanggaran.append(raw)
            continue

        if any(rel_lower.endswith(ext) for ext in EKSTENSI_TERLARANG):
            pelanggaran.append(raw)
            continue

    return pelanggaran


def verifikasi_arsip(jalur_zip: Path):
    """Periksa integritas zip + kebersihan entri, kembalikan dict ringkasan atau raise ValueError."""
    jalur = Path(jalur_zip)
    if not jalur.is_file():
        raise FileNotFoundError(f"Arsip tidak ditemukan: {jalur}")

    with zipfile.ZipFile(jalur, "r") as zf:
        rusak = zf.testzip()
        if rusak is not None:
            raise ValueError(f"Arsip korup pada entri: {rusak}")
        nama_entri = zf.namelist()

    if not nama_entri:
        raise ValueError("Arsip kosong.")

    pelanggaran = periksa_entri_terlarang(nama_entri)
    if pelanggaran:
        contoh = ", ".join(pelanggaran[:5])
        raise ValueError(
            f"Arsip mengandung {len(pelanggaran)} berkas terlarang (KW-13): {contoh}"
        )

    sha256 = hashlib.sha256()
    with jalur.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            sha256.update(chunk)

    return {
        "path": str(jalur),
        "jumlah_entri": len(nama_entri),
        "ukuran_bytes": jalur.stat().st_size,
        "sha256": sha256.hexdigest(),
    }


def buat_arsip_rilis(*, ref: str = "HEAD", output: Path = None, prefix: str = "KataWarga/"):
    """Bangun arsip zip bersih memakai `git archive`, lalu langsung verifikasi integritasnya."""
    if output is None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        output = ROOT_DIR / "dist" / f"katawarga-release-{stamp}.zip"
    else:
        output = Path(output)

    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "git",
        "-C",
        str(ROOT_DIR),
        "archive",
        "--format=zip",
        f"--prefix={prefix}",
        "-o",
        str(output),
        ref,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"git archive gagal: {res.stderr.strip() or res.stdout.strip()}")

    try:
        return verifikasi_arsip(output)
    except Exception:
        if output.exists():
            output.unlink()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Buat atau verifikasi arsip rilis bersih KataWarga tanpa .venv/db/secrets (KW-13)."
    )
    parser.add_argument("--ref", default="HEAD", help="Git ref/branch/tag yang dikemas (default: HEAD).")
    parser.add_argument("--output", "-o", default=None, help="Path file .zip keluaran (default: dist/katawarga-release-<ts>.zip).")
    parser.add_argument("--verify", default=None, help="Verifikasi file .zip yang sudah ada tanpa membuat ulang.")
    args = parser.parse_args(argv)

    try:
        if args.verify:
            info = verifikasi_arsip(Path(args.verify))
        else:
            info = buat_arsip_rilis(ref=args.ref, output=Path(args.output) if args.output else None)
    except Exception as exc:
        print(f"GAGAL: {exc}", file=sys.stderr)
        return 1

    ukuran_mb = info["ukuran_bytes"] / (1024 * 1024)
    print(f"OK: {info['path']}")
    print(f"Entri   : {info['jumlah_entri']}")
    print(f"Ukuran  : {ukuran_mb:.2f} MB ({info['ukuran_bytes']} bytes)")
    print(f"SHA-256 : {info['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
