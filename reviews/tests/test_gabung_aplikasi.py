"""
TDD tests untuk pencegahan duplikat Aplikasi (bug M-Pajak ganda), command gabung_aplikasi,
dan penyembunyian ghost duplicate 0-ulasan di Dashboard.
"""
from datetime import date
from io import StringIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from dashboard.services.metrics import ringkasan_dashboard
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from reviews.models import Aplikasi, Ulasan
from reviews.services.importer import import_reviews_csv


pytestmark = pytest.mark.django_db


def _csv(text):
    return SimpleUploadedFile("ulasan.csv", text.encode("utf-8"), content_type="text/csv")


def test_importer_menolak_nama_aplikasi_sama_dengan_package_name_berbeda():
    Aplikasi.objects.create(
        nama_aplikasi="M-Pajak",
        package_name="id.go.pajak.djp",
        kategori="Perpajakan",
    )
    payload = _csv(
        "package_name,nama_aplikasi,review_id,isi_ulasan,tanggal_ulasan,skor_bintang\n"
        "id.go.pajak.mpajak,M-Pajak,rev-1,Aplikasi M-Pajak sering gagal login,2026-11-01,1\n"
    )

    hasil = import_reviews_csv(payload)

    assert hasil["ok"] is False
    assert hasil["committed"] is False
    assert any("id.go.pajak.djp" in e for e in hasil["errors"])
    assert Aplikasi.objects.filter(package_name="id.go.pajak.mpajak").count() == 0
    assert Ulasan.objects.count() == 0


def test_gabung_aplikasi_dry_run_dan_eksekusi_pindahkan_ulasan_cluster_dan_dedup_review_id():
    from reviews.services.aplikasi import gabung_aplikasi

    kanonik = Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="id.go.pajak.djp")
    duplikat = Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="id.go.pajak.mpajak")

    # Review yang sama persis review_id-nya ada di kedua app -> tidak boleh IntegrityError
    Ulasan.objects.create(
        aplikasi=kanonik, review_id="dup-1", isi_ulasan="Sudah ada di kanonik",
        tanggal_ulasan=date(2026, 11, 1), skor_bintang=1,
    )
    Ulasan.objects.create(
        aplikasi=duplikat, review_id="dup-1", isi_ulasan="Duplikat review_id di sumber",
        tanggal_ulasan=date(2026, 11, 1), skor_bintang=1,
    )
    u_pindah = Ulasan.objects.create(
        aplikasi=duplikat, review_id="unik-2", isi_ulasan="Harus pindah ke kanonik",
        tanggal_ulasan=date(2026, 11, 2), skor_bintang=2,
    )
    he = HasilEkstraksi.objects.create(ulasan=u_pindah, teks_what="login stabil", skor_confidence=0.9)
    cluster = Cluster.objects.create(aplikasi=duplikat, nama_topik="Kendala Login", jumlah_anggota=1)
    ClusterAnggota.objects.create(cluster=cluster, hasil_ekstraksi=he)

    # 1. dry-run tidak mengubah DB
    r_dry = gabung_aplikasi(duplikat, kanonik, dry_run=True)
    assert r_dry.dry_run is True
    assert r_dry.ulasan_dipindah == 1
    assert r_dry.ulasan_duplikat_dihapus == 1
    assert r_dry.cluster_dipindah == 1
    assert Aplikasi.objects.filter(pk=duplikat.pk).exists()

    # 2. eksekusi sungguhan memindahkan data & menghapus aplikasi duplikat
    r_real = gabung_aplikasi(duplikat, kanonik, dry_run=False)
    assert r_real.dry_run is False
    assert r_real.ulasan_dipindah == 1
    assert r_real.ulasan_duplikat_dihapus == 1
    assert r_real.cluster_dipindah == 1
    assert not Aplikasi.objects.filter(pk=duplikat.pk).exists()
    assert Ulasan.objects.filter(aplikasi=kanonik).count() == 2
    cluster.refresh_from_db()
    assert cluster.aplikasi_id == kanonik.pk


def test_command_gabung_aplikasi_otomatis_pilih_kanonik_dari_settings():
    kanonik = Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="id.go.pajak.djp")
    ghost = Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="dummy.mpajak")
    Ulasan.objects.create(
        aplikasi=ghost, review_id="rev-99", isi_ulasan="Ulasan di app non-kanonik",
        tanggal_ulasan=date(2026, 11, 5), skor_bintang=1,
    )

    out = StringIO()
    call_command("gabung_aplikasi", "--dry-run", stdout=out)
    assert "dummy.mpajak" in out.getvalue()
    assert "id.go.pajak.djp" in out.getvalue()
    assert Aplikasi.objects.filter(pk=ghost.pk).exists()

    out2 = StringIO()
    call_command("gabung_aplikasi", stdout=out2)
    assert not Aplikasi.objects.filter(pk=ghost.pk).exists()
    assert Ulasan.objects.filter(aplikasi=kanonik, review_id="rev-99").exists()


def test_dashboard_sembunyikan_duplikat_nol_ulasan_tapi_tetap_tampilkan_app_unik_kosong():
    app_isi = Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="id.go.pajak.djp")
    Aplikasi.objects.create(nama_aplikasi="M-Pajak", package_name="id.go.pajak.lama")  # duplikat 0 ulasan
    app_unik_kosong = Aplikasi.objects.create(nama_aplikasi="IKD", package_name="gov.dukcapil.mobile_id")
    Ulasan.objects.create(
        aplikasi=app_isi, isi_ulasan="Login gagal terus", tanggal_ulasan=date(2026, 11, 1), skor_bintang=1,
    )

    data = ringkasan_dashboard()
    pkgs = [a.package_name for a in data["aplikasi"]]
    assert "id.go.pajak.djp" in pkgs
    assert "id.go.pajak.lama" not in pkgs
    assert app_unik_kosong.package_name in pkgs
