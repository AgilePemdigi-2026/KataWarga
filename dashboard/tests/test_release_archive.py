"""Tests untuk Issue #57 ([INFRA-10] KW-13): arsip rilis bersih via scripts/build_release.py."""
import zipfile

import pytest

from scripts.build_release import buat_arsip_rilis, periksa_entri_terlarang, verifikasi_arsip


def test_periksa_entri_terlarang_deteksi_venv_db_env_dan_izinkan_env_example():
    bersih = [
        "KataWarga/manage.py",
        "KataWarga/.env.example",
        "KataWarga/config/settings/base.py",
    ]
    assert periksa_entri_terlarang(bersih) == []

    kotor = [
        "KataWarga/.venv/Lib/site-packages/django/__init__.py",
        "KataWarga/db.sqlite3",
        "KataWarga/.env",
        "KataWarga/.env.local",
        "KataWarga/logs/scraping.log",
        "KataWarga/app/__pycache__/views.cpython-312.pyc",
    ]
    pelanggaran = periksa_entri_terlarang(kotor)
    assert len(pelanggaran) == len(kotor)


def test_verifikasi_arsip_menolak_zip_berisi_berkas_lokal(tmp_path):
    zip_kotor = tmp_path / "kotor.zip"
    with zipfile.ZipFile(zip_kotor, "w") as zf:
        zf.writestr("KataWarga/manage.py", "# ok")
        zf.writestr("KataWarga/.env", "SECRET=bocoran")

    with pytest.raises(ValueError, match="terlarang"):
        verifikasi_arsip(zip_kotor)


def test_buat_arsip_rilis_menghasilkan_zip_bersih_dan_checksum(tmp_path):
    target = tmp_path / "katawarga-test.zip"
    info = buat_arsip_rilis(ref="HEAD", output=target)

    assert target.is_file()
    assert info["jumlah_entri"] > 20
    assert len(info["sha256"]) == 64
    assert verifikasi_arsip(target)["sha256"] == info["sha256"]
