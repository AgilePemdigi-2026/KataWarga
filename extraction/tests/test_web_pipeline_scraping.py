"""
TDD tests untuk alur penuh tombol web 'Jalankan Ekstraksi':
  Scraping Play Store (per-app atomic, Sort.NEWEST) -> Ekstraksi AI -> Klasifikasi -> Clustering (bangun_ulang=True) -> Penamaan Cluster.
"""
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.urls import reverse

from accounts.models import User
from extraction.models import JobPipeline, NotifikasiPipeline
from reviews.models import Aplikasi
from reviews.services import ingest
from reviews.services.scraper import ScrapingError


pytestmark = pytest.mark.django_db


def _re_user(username='re_webscrape'):
    return User.objects.create_user(
        username=username,
        email=f'{username}@katawarga.test',
        password='Password123!',
        role=User.RolePengguna.REQUIREMENTS_ENGINEER,
        is_active=True,
    )


def test_normalisasi_opsi_pipeline_default_dan_validasi_ketat():
    from extraction.services.job_pipeline import normalisasi_opsi_pipeline

    Aplikasi.objects.create(nama_aplikasi='SATU SEHAT', package_name='com.telkom.tracencare', aktif=True)
    Aplikasi.objects.create(nama_aplikasi='Nonaktif', package_name='id.tidak.aktif', aktif=False)

    # Default tanpa payload form: scraping aktif, 250/app, semua app, semua bintang
    assert normalisasi_opsi_pipeline({}) == {
        'tarik_ulasan': True,
        'jumlah_scrape': 250,
        'aplikasi_pkg': [],
        'skor_list': [],
    }

    # Form UI dengan checkbox tarik_ulasan dimatikan (mis. habis Impor CSV)
    assert normalisasi_opsi_pipeline({'opsi_form': '1', 'jumlah_scrape': '500'})['tarik_ulasan'] is False

    # Nilai jumlah ilegal / package ilegal ditolak dengan fallback aman
    opsi = normalisasi_opsi_pipeline({
        'opsi_form': '1',
        'tarik_ulasan': '1',
        'jumlah_scrape': '999999',
        'aplikasi': 'id.tidak.aktif',
        'filter_bintang': 'keluhan',
    })
    assert opsi == {
        'tarik_ulasan': True,
        'jumlah_scrape': 250,
        'aplikasi_pkg': [],
        'skor_list': [1, 2, 3],
    }

    # Nilai valid: 1000 ulasan khusus 1 app aktif
    opsi_valid = normalisasi_opsi_pipeline({
        'opsi_form': '1',
        'tarik_ulasan': '1',
        'jumlah_scrape': '1000',
        'aplikasi': 'com.telkom.tracencare',
        'filter_bintang': 'semua',
    })
    assert opsi_valid == {
        'tarik_ulasan': True,
        'jumlah_scrape': 1000,
        'aplikasi_pkg': ['com.telkom.tracencare'],
        'skor_list': [],
    }


def test_pipeline_page_render_kontrol_scraping_dan_post_simpan_opsi(client):
    app = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='gov.dukcapil.mobile_id', aktif=True)
    re_user = _re_user('re_form_opsi')
    client.force_login(re_user)

    html = client.get(reverse('extraction:pipeline')).content.decode('utf-8')
    assert 'name="tarik_ulasan"' in html
    assert 'name="jumlah_scrape"' in html
    assert 'name="filter_bintang"' in html
    assert 'value="250"' in html
    assert 'value="1000"' in html
    assert 'Jalankan Ekstraksi' in html

    diluncurkan = []
    with patch('extraction.services.job_pipeline.luncurkan_subprocess', side_effect=diluncurkan.append):
        resp = client.post(reverse('extraction:run_pipeline'), {
            'opsi_form': '1',
            'tarik_ulasan': '1',
            'aplikasi': app.package_name,
            'jumlah_scrape': '250',
            'filter_bintang': 'keluhan',
        })
    assert resp.status_code == 302
    job = JobPipeline.objects.get()
    assert diluncurkan == [job.pk]
    assert job.opsi == {
        'tarik_ulasan': True,
        'jumlah_scrape': 250,
        'aplikasi_pkg': ['gov.dukcapil.mobile_id'],
        'skor_list': [1, 2, 3],
    }


def test_eksekusi_job_5_tahap_scraping_ekstrak_klasifikasi_cluster_bangun_ulang_namai():
    from extraction.services.job_pipeline import eksekusi_job

    app1 = Aplikasi.objects.create(nama_aplikasi='SATU SEHAT', package_name='com.telkom.tracencare', aktif=True)
    app2 = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='gov.dukcapil.mobile_id', aktif=True)
    job = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        opsi={
            'tarik_ulasan': True,
            'jumlah_scrape': 250,
            'aplikasi_pkg': [],
            'skor_list': [],
        },
    )

    scrape_calls = []
    cmd_calls = []

    def fake_scrape(app, *, jumlah, cfg, skor_list=None, atomic_per_app=True, **kwargs):
        scrape_calls.append((app.package_name, jumlah, skor_list, atomic_per_app))
        return ingest.Hasil(diterima=250, baru=200, duplikat=50, lolos=120, dibuang=80), None, None

    def fake_cmd(nama, *args, **kwargs):
        cmd_calls.append((nama, kwargs))

    hasil = eksekusi_job(job.pk, command_runner=fake_cmd, scraper_runner=fake_scrape)
    hasil.refresh_from_db()

    assert hasil.status == JobPipeline.Status.SELESAI
    assert hasil.tahap == JobPipeline.Tahap.SELESAI
    assert scrape_calls == [
        (app1.package_name, 250, None, True),
        (app2.package_name, 250, None, True),
    ]
    assert [c[0] for c in cmd_calls] == [
        'extract_reviews', 'klasifikasi_jenis', 'cluster_reviews', 'namai_cluster',
    ]
    # Clustering wajib memakai bangun_ulang=True agar ulasan baru bergabung ke cluster MENUNGGU_VALIDASI
    cluster_kwargs = dict(cmd_calls)['cluster_reviews']
    assert cluster_kwargs.get('bangun_ulang') is True
    assert '400' in hasil.ringkasan  # 200 + 200 ulasan baru


def test_eksekusi_job_isolasi_kegagalan_scraping_satu_app_dan_catat_notifikasi():
    from extraction.services.job_pipeline import eksekusi_job

    Aplikasi.objects.create(nama_aplikasi='App Gagal', package_name='id.app.gagal', aktif=True)
    Aplikasi.objects.create(nama_aplikasi='App Sukses', package_name='id.app.sukses', aktif=True)
    job = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        opsi={'tarik_ulasan': True, 'jumlah_scrape': 100, 'aplikasi_pkg': [], 'skor_list': []},
    )

    cmd_calls = []

    def fake_scrape(app, **kwargs):
        if app.package_name == 'id.app.gagal':
            return ingest.Hasil(), None, ScrapingError('Play Store rate limit')
        return ingest.Hasil(diterima=100, baru=80, lolos=50, dibuang=30), None, None

    hasil = eksekusi_job(
        job.pk,
        command_runner=lambda nama, *a, **kw: cmd_calls.append(nama),
        scraper_runner=fake_scrape,
    )
    hasil.refresh_from_db()

    # Tetap selesai untuk app lain dan mencatat NotifikasiPipeline
    assert hasil.status == JobPipeline.Status.SELESAI
    assert cmd_calls == ['extract_reviews', 'klasifikasi_jenis', 'cluster_reviews', 'namai_cluster']
    assert 'App Gagal' in hasil.peringatan
    notif = NotifikasiPipeline.objects.filter(tahap=NotifikasiPipeline.Tahap.SCRAPING).first()
    assert notif is not None
    assert 'App Gagal' in notif.judul


@override_settings(SCRAPER_TARGET_APPS=[
    {'nama_aplikasi': 'SATU SEHAT', 'package_name': 'com.telkom.tracencare', 'kategori': 'Kesehatan'},
    {'nama_aplikasi': 'IKD', 'package_name': 'gov.dukcapil.mobile_id', 'kategori': 'Kependudukan'},
])
def test_eksekusi_job_auto_seed_aplikasi_dan_bagi_kuota_per_bintang():
    from extraction.services.job_pipeline import eksekusi_job

    assert Aplikasi.objects.count() == 0
    job = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        opsi={
            'tarik_ulasan': True,
            'jumlah_scrape': 250,
            'aplikasi_pkg': [],
            'skor_list': [1, 2, 3],
        },
    )

    scrape_calls = []

    def fake_scrape(app, *, jumlah, skor_list=None, **kwargs):
        scrape_calls.append((app.package_name, jumlah, skor_list))
        return ingest.Hasil(baru=10, lolos=8), None, None

    hasil = eksekusi_job(
        job.pk,
        command_runner=lambda nama, *a, **kw: None,
        scraper_runner=fake_scrape,
    )
    assert hasil.status == JobPipeline.Status.SELESAI
    assert Aplikasi.objects.filter(aktif=True).count() == 2
    # 250 dibagi 3 bintang = ceil(250/3) = 84 per bintang agar total ~250, bukan 750
    assert scrape_calls == [
        ('com.telkom.tracencare', 84, [1, 2, 3]),
        ('gov.dukcapil.mobile_id', 84, [1, 2, 3]),
    ]


def test_status_partial_tampilkan_tahap_scraping_aktif(client):
    re_user = _re_user('re_status_scrape')
    client.force_login(re_user)

    job = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        tahap=JobPipeline.Tahap.SCRAPING,
        dipicu_oleh=re_user,
    )
    resp = client.get(f"{reverse('extraction:pipeline_status')}?pantau={job.pk}", HTTP_HX_REQUEST='true')
    assert resp.status_code == 200
    body = resp.content.decode('utf-8')
    assert 'Scraping Play Store' in body
