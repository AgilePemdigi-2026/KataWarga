# Prosedur Pembuatan & Verifikasi Arsip Rilis Bersih (KW-13 / Issue #57)

Gunakan skrip `scripts/build_release.py` (berbasis `git archive`) agar paket rilis tidak membawa `.venv/`, `db.sqlite3`, `.env`, `logs/*.log`, cache, atau bobot model lokal.

## 1. Membuat arsip rilis

```bash
python scripts/build_release.py
# atau tentukan ref & path output:
python scripts/build_release.py --ref main --output dist/katawarga-v1.0.zip
```

Keluaran otomatis disimpan di `dist/` (diabaikan Git), diverifikasi isinya, dan menampilkan jumlah entri, ukuran berkas, serta checksum **SHA-256**.

## 2. Verifikasi integritas arsip yang sudah ada

```bash
python scripts/build_release.py --verify dist/katawarga-v1.0.zip
```

Skrip gagal (exit code `1`) jika ditemukan:
- Direktori terlarang: `.venv/`, `venv/`, `node_modules/`, `__pycache__/`, `staticfiles/`, `.git/`.
- Berkas sensitif/lokal: `.env`, `.env.*` (kecuali `.env.example`), `db.sqlite3`, `*.log`, `*.pyc`, `*.pt`/`*.bin`/`*.safetensors`.
- Entri zip yang korup (`ZipFile.testzip()`).
