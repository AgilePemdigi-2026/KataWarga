"""
TDD tests untuk Issue #23 ([BL-05D] FR-EKS-01, 09, 10, 11, 12):
- Orkestrasi utuh `extraction/services/pipeline.py` dan command `run_pipeline`:
  scrape -> filter -> ekstrak -> cluster (status MENUNGGU_VALIDASI).
- Isolasi kegagalan per aplikasi: 1 aplikasi gagal scraping -> data lama aman, aplikasi lain tetap lanjut,
  dan `NotifikasiPipeline` otomatis dibuat untuk Requirements Engineer.
- RE melihat notifikasi kegagalan di halaman `/ekstraksi/` dan bisa menandainya dibaca (Analyst/PO 403).
"""
from datetime import datetime
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings
from django.urls import reverse

from accounts.models import User
from extraction.models import Cluster, HasilEkstraksi
from reviews.models import Aplikasi, Ulasan
from reviews.services import scraper


pytestmark = pytest.mark.django_db

CFG_SCRAPE = {
    "lang": "id",
    "country": "id",
    "jumlah_default": 5,
    "batch_size": 5,
    "jeda_detik": 0,
    "max_retry": 0,
    "backoff_dasar_detik": 0,
    "min_kata": 3,
    "pola_generik": ["bagus"],
    "samarkan_username": True,
}


def _reviews_palsu(prefix):
    return [
        {
            "reviewId": f"{prefix}-1",
            "userName": "Warga A",
            "content": "Aplikasi selalu force close saat login pakai NIK",
            "score": 1,
            "at": datetime(2026, 11, 1, 9, 0),
        },
        {
            "reviewId": f"{prefix}-2",
            "userName": "Warga B",
            "content": "bagus",  # harus terbuang filter
            "score": 5,
            "at": datetime(2026, 11, 1, 9, 5),
        },
    ]


@override_settings(SCRAPING=CFG_SCRAPE)
def test_pipeline_end_to_end_menghasilkan_cluster_menunggu_validasi():
    from extraction.services.pipeline import jalankan_pipeline

    app = Aplikasi.objects.create(nama_aplikasi="SATU SEHAT", package_name="com.telkom.tracencare")

    def mock_fetcher(pkg, lang, country, count, token):
        return _reviews_palsu("ss"), None

    hasil = jalankan_pipeline(
        jumlah_scrape=2,
        ekstraktor_nama="aturan",
        metode_cluster="tfidf",
        fetcher=mock_fetcher,
        sleep=lambda _: None,
    )

    assert hasil.scraping_baru == 2
    assert hasil.scraping_gagal == []
    assert Ulasan.objects.filter(aplikasi=app, status_filter=Ulasan.StatusFilter.LOLOS).count() == 1
    assert Ulasan.objects.filter(aplikasi=app, status_filter=Ulasan.StatusFilter.DIBUANG).count() == 1
    assert HasilEkstraksi.objects.count() >= 1
    cluster = Cluster.objects.first()
    assert cluster is not None
    assert cluster.aplikasi_id == app.pk
    assert cluster.status_cluster == Cluster.StatusCluster.MENUNGGU_VALIDASI


@override_settings(SCRAPING=CFG_SCRAPE)
def test_pipeline_isolasi_kegagalan_app_catat_notifikasi_re_dan_command_exit_nonzero():
    from extraction.models import NotifikasiPipeline

    app_gagal = Aplikasi.objects.create(nama_aplikasi="App Gagal", package_name="pkg.gagal")
    app_ok = Aplikasi.objects.create(nama_aplikasi="App OK", package_name="pkg.ok")
    Ulasan.objects.create(
        aplikasi=app_gagal,
        review_id="lama-utuh",
        isi_ulasan="Ulasan lama tidak boleh berubah atau hilang",
        tanggal_ulasan="2026-10-01",
        skor_bintang=2,
    )

    def mock_fetcher(pkg, lang, country, count, token):
        if pkg == "pkg.gagal":
            raise ConnectionError("Play Store sedang down")
        return _reviews_palsu("ok"), None

    with patch.object(scraper, "_fetcher_play_store", mock_fetcher):
        with pytest.raises(CommandError):
            call_command(
                "run_pipeline",
                count=2,
                extractor="aturan",
                metode="tfidf",
                stdout=StringIO(),
                stderr=StringIO(),
            )

    # Data lama app gagal aman, app OK tetap berhasil sampai cluster
    assert Ulasan.objects.filter(aplikasi=app_gagal, review_id="lama-utuh").exists()
    assert Ulasan.objects.filter(aplikasi=app_ok).count() == 2
    assert Cluster.objects.filter(aplikasi=app_ok, status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI).exists()

    # Notifikasi kegagalan untuk RE tercatat
    notif = NotifikasiPipeline.objects.filter(aplikasi=app_gagal, dibaca=False).first()
    assert notif is not None
    assert notif.tingkat == NotifikasiPipeline.Tingkat.ERROR
    assert notif.tahap == NotifikasiPipeline.Tahap.SCRAPING
    assert "Play Store" in notif.pesan


def test_re_melihat_dan_menandai_dibaca_notifikasi_sedangkan_analyst_403(client):
    from extraction.models import NotifikasiPipeline

    re_user = User.objects.create_user(
        username="re_notif", email="re_notif@katawarga.test", password="Password123!",
        role=User.RolePengguna.REQUIREMENTS_ENGINEER, is_active=True,
    )
    analyst_user = User.objects.create_user(
        username="an_notif", email="an_notif@katawarga.test", password="Password123!",
        role=User.RolePengguna.ANALYST, is_active=True,
    )
    app = Aplikasi.objects.create(nama_aplikasi="IKD", package_name="gov.dukcapil.mobile_id")
    notif = NotifikasiPipeline.objects.create(
        tingkat=NotifikasiPipeline.Tingkat.ERROR,
        tahap=NotifikasiPipeline.Tahap.SCRAPING,
        aplikasi=app,
        judul="Scraping IKD gagal",
        pesan="Koneksi Play Store timeout",
    )

    baca_url = reverse("extraction:baca_notifikasi", kwargs={"pk": notif.pk})

    # Analyst tidak boleh menandai dibaca notifikasi RE
    client.force_login(analyst_user)
    assert client.post(baca_url).status_code == 403

    # RE melihat notifikasi di halaman pipeline lalu menandai dibaca
    client.force_login(re_user)
    html = client.get(reverse("extraction:pipeline")).content.decode("utf-8")
    assert "Scraping IKD gagal" in html
    assert "Koneksi Play Store timeout" in html

    resp = client.post(baca_url)
    assert resp.status_code == 302
    notif.refresh_from_db()
    assert notif.dibaca is True
