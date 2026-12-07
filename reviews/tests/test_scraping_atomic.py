"""
TDD tests untuk Issue #55 ([DATA-03] KW-09):
- Kebijakan default atomic per-app: bila batch #2 gagal mid-app, batch #1 TIDAK tersimpan
  (nol commit parsial), data lama aman, aplikasi lain tetap lanjut, dan RiwayatScraping mencatat GAGAL.
- Mode --checkpoint-parsial: batch #1 tersimpan idempoten + last_success_checkpoint tercatat + status PARSIAL;
  penarikan ulang tidak menduplikasi ulasan.
- Sukses mencatat status BERHASIL dan last_success_checkpoint.
"""
from datetime import datetime
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from reviews.models import Aplikasi, Ulasan
from reviews.services import scraper


pytestmark = pytest.mark.django_db

CFG_CEPAT = {
    "lang": "id",
    "country": "id",
    "jumlah_default": 10,
    "batch_size": 3,
    "jeda_detik": 0,
    "max_retry": 0,
    "backoff_dasar_detik": 0,
    "min_kata": 3,
    "pola_generik": ["bagus"],
    "samarkan_username": True,
}


def _batch(awal, n):
    return [
        {
            "reviewId": f"rev-{awal + i}",
            "userName": f"User {awal + i}",
            "content": f"Aplikasi sering gagal login pada halaman utama ke-{awal + i}",
            "score": 1,
            "at": datetime(2026, 11, 1, 10, 0),
        }
        for i in range(n)
    ]


@override_settings(SCRAPING=CFG_CEPAT)
def test_atomic_per_app_gagal_di_batch_kedua_tidak_simpan_batch_pertama():
    from reviews.models import RiwayatScraping

    app_gagal = Aplikasi.objects.create(nama_aplikasi="App Gagal", package_name="pkg.gagal")
    app_ok = Aplikasi.objects.create(nama_aplikasi="App OK", package_name="pkg.ok")
    Ulasan.objects.create(
        aplikasi=app_gagal,
        review_id="lama-1",
        isi_ulasan="Data lama yang harus tetap utuh",
        tanggal_ulasan="2026-10-01",
        skor_bintang=2,
    )

    panggilan = {"pkg.gagal": 0}

    def fetcher(pkg, lang, country, count, token):
        if pkg == "pkg.gagal":
            panggilan[pkg] += 1
            if panggilan[pkg] == 1:
                return _batch(1, count), "tok-2"
            raise TimeoutError("Play Store timeout pada batch 2")
        if token is None:
            return _batch(100, count), "ok-tok-2"
        return _batch(100 + count, count), None

    with patch.object(scraper, "_fetcher_play_store", fetcher):
        with pytest.raises(CommandError):
            call_command("scrape_reviews", count=6, stdout=StringIO(), stderr=StringIO())

    # Atomic per-app: batch 1 milik pkg.gagal TIDAK boleh tersimpan; data lama tetap ada
    assert list(Ulasan.objects.filter(aplikasi=app_gagal).values_list("review_id", flat=True)) == ["lama-1"]
    # Aplikasi lain tetap berhasil
    assert Ulasan.objects.filter(aplikasi=app_ok).count() == 6

    log_gagal = RiwayatScraping.objects.filter(aplikasi=app_gagal).first()
    assert log_gagal is not None
    assert log_gagal.status == RiwayatScraping.Status.GAGAL
    assert log_gagal.kebijakan == RiwayatScraping.Kebijakan.ATOMIC
    assert "timeout" in log_gagal.pesan_error.lower()

    log_ok = RiwayatScraping.objects.filter(aplikasi=app_ok).first()
    assert log_ok is not None
    assert log_ok.status == RiwayatScraping.Status.BERHASIL
    assert log_ok.jumlah_baru == 6
    assert log_ok.last_success_checkpoint == "rev-100"


@override_settings(SCRAPING=CFG_CEPAT)
def test_mode_checkpoint_parsial_simpan_batch_pertama_dan_idempoten_saat_ulang():
    from reviews.models import RiwayatScraping

    app = Aplikasi.objects.create(nama_aplikasi="App Parsial", package_name="pkg.parsial")
    panggilan = {"n": 0}

    def fetcher_putus(pkg, lang, country, count, token):
        panggilan["n"] += 1
        if panggilan["n"] == 1:
            return _batch(1, count), "tok-2"
        raise ConnectionError("Putus di batch kedua")

    with patch.object(scraper, "_fetcher_play_store", fetcher_putus):
        with pytest.raises(CommandError):
            call_command(
                "scrape_reviews",
                app=["pkg.parsial"],
                count=6,
                checkpoint_parsial=True,
                stdout=StringIO(),
                stderr=StringIO(),
            )

    assert Ulasan.objects.filter(aplikasi=app).count() == 3
    log1 = RiwayatScraping.objects.filter(aplikasi=app).first()
    assert log1.status == RiwayatScraping.Status.PARSIAL
    assert log1.kebijakan == RiwayatScraping.Kebijakan.CHECKPOINT
    assert log1.last_success_checkpoint == "rev-1"
    assert "Putus" in log1.pesan_error

    # Penarikan ulang sukses penuh: tidak menduplikasi 3 ulasan awal, menambah 3 sisanya
    def fetcher_penuh(pkg, lang, country, count, token):
        awal = 1 if token is None else 4
        next_tok = "tok-2" if token is None else None
        return _batch(awal, count), next_tok

    with patch.object(scraper, "_fetcher_play_store", fetcher_penuh):
        call_command(
            "scrape_reviews",
            app=["pkg.parsial"],
            count=6,
            checkpoint_parsial=True,
            stdout=StringIO(),
            stderr=StringIO(),
        )

    assert Ulasan.objects.filter(aplikasi=app).count() == 6
    log2 = RiwayatScraping.objects.filter(aplikasi=app).first()
    assert log2.status == RiwayatScraping.Status.BERHASIL
    assert log2.jumlah_baru == 3
    assert log2.jumlah_duplikat == 3
