"""
TDD tests untuk mencegah User Story mentah dari EkstraktorAturan (0.60) di produksi:
1. Auto-deteksi default ekstraktor: explicit env > LLM_BASE_URL/OLLAMA_BASE_URL ('kampus')
   > GEMINI_API_KEY ('gemini') > fallback ('aturan').
2. `bersihkan_hasil_aturan()` & `extract_reviews --ganti-aturan`: hapus hasil 'aturan',
   cluster & UserStory belum disetujui yang berasal dari 'aturan', lindungi story DISETUJUI
   serta hasil LLM, lalu ekstrak ulang dengan LLM.
3. Halaman `/ekstraksi/` menampilkan ekstraktor aktif dan peringatan bila masih ada hasil 'aturan'.
"""
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.urls import reverse

from accounts.models import User
from backlog.models import BacklogItem
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from extraction.services.base import Ekstraktor, HasilEkstrak
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory


pytestmark = pytest.mark.django_db


class _FakeLLMEkstraktor(Ekstraktor):
    nama = 'kampus'
    model = 'qwen3:14b'
    versi_prompt = 'v5'

    def ekstrak(self, teks):
        return [
            HasilEkstrak(
                who='wajib pajak',
                what='melakukan login ke aplikasi M-Pajak dengan stabil',
                why='',
                confidence=0.92,
                user_story='Sebagai wajib pajak, saya ingin melakukan login ke aplikasi M-Pajak dengan stabil',
                evidence=teks[:50],
            )
        ]


def test_ekstraktor_default_prioritaskan_explicit_lalu_kampus_lalu_gemini_lalu_aturan():
    from config.settings.base import pilih_ekstraktor_default

    assert pilih_ekstraktor_default({'EXTRACTION_EKSTRAKTOR': 'gemini', 'LLM_BASE_URL': 'http://x/v1'}) == 'gemini'
    assert pilih_ekstraktor_default({'EXTRACTION_EKSTRAKTOR': 'aturan', 'GEMINI_API_KEY': 'k'}) == 'aturan'
    assert pilih_ekstraktor_default({'LLM_BASE_URL': 'http://192.168.88.237:11434/v1', 'GEMINI_API_KEY': 'k'}) == 'kampus'
    assert pilih_ekstraktor_default({'OLLAMA_BASE_URL': 'http://192.168.88.237:11434/v1'}) == 'kampus'
    assert pilih_ekstraktor_default({'GEMINI_API_KEY': 'fake-key'}) == 'gemini'
    assert pilih_ekstraktor_default({}) == 'aturan'


def test_bersihkan_hasil_aturan_hapus_mentah_lindungi_backlog_disetujui_dan_hasil_llm():
    from extraction.services.runner import bersihkan_hasil_aturan

    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    u_aturan = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login aja GK bisa', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    u_approved = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='error bayar pajak', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    u_llm = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='fitur cetak bukti potong', tanggal_ulasan=date(2026, 12, 1), skor_bintang=2,
    )
    u_kosong = Ulasan.objects.create(
        aplikasi=app,
        isi_ulasan='aplikasi lemot banget pas buka',
        tanggal_ulasan=date(2026, 12, 1),
        skor_bintang=1,
        status_filter=Ulasan.StatusFilter.DIBUANG,
        alasan_filter=Ulasan.AlasanFilter.TANPA_KEBUTUHAN,
    )

    # 1) Hasil aturan di cluster dengan UserStory MENUNGGU_PERSETUJUAN -> HARUS dibersihkan
    he_aturan = HasilEkstraksi.objects.create(
        ulasan=u_aturan, teks_who='', teks_what='login aja GK bisa',
        skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )
    c_aturan = Cluster.objects.create(aplikasi=app, nama_topik='Login gagal', jumlah_anggota=1)
    ClusterAnggota.objects.create(cluster=c_aturan, hasil_ekstraksi=he_aturan)
    us_pending = UserStory.objects.create(
        cluster=c_aturan, peran='pengguna M-Pajak', kebutuhan='login aja GK bisa',
        status_persetujuan=UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN,
    )

    # 2) Hasil aturan di cluster yang sudah DISETUJUI ke Sprint Backlog -> HARUS DILINDUNGI
    he_approved = HasilEkstraksi.objects.create(
        ulasan=u_approved, teks_who='', teks_what='error bayar pajak',
        skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )
    c_approved = Cluster.objects.create(aplikasi=app, nama_topik='Bayar pajak', jumlah_anggota=1)
    ClusterAnggota.objects.create(cluster=c_approved, hasil_ekstraksi=he_approved)
    us_approved = UserStory.objects.create(
        cluster=c_approved, peran='wajib pajak', kebutuhan='membayar pajak lancar',
        status_persetujuan=UserStory.StatusPersetujuan.DISETUJUI,
    )
    BacklogItem.objects.create(user_story=us_approved)

    # 3) Hasil LLM -> HARUS DILINDUNGI
    he_llm = HasilEkstraksi.objects.create(
        ulasan=u_llm, teks_who='wajib pajak', teks_what='mencetak bukti potong',
        skor_confidence=Decimal('0.9500'), nama_ekstraktor='kampus', model_llm='qwen3:14b',
    )

    # dry-run tidak menghapus apa pun
    r_dry = bersihkan_hasil_aturan(dry_run=True)
    assert r_dry['hasil_dihapus'] == 1
    assert r_dry['cluster_dihapus'] == 1
    assert r_dry['story_dihapus'] == 1
    assert HasilEkstraksi.objects.filter(pk=he_aturan.pk).exists()

    # Eksekusi sungguhan
    r = bersihkan_hasil_aturan(dry_run=False)
    assert r['hasil_dihapus'] == 1
    assert r['cluster_dihapus'] == 1
    assert r['story_dihapus'] == 1
    assert r['ulasan_dibuka'] == 1

    assert not HasilEkstraksi.objects.filter(pk=he_aturan.pk).exists()
    assert not Cluster.objects.filter(pk=c_aturan.pk).exists()
    assert not UserStory.objects.filter(pk=us_pending.pk).exists()

    # Approved backlog & LLM extraction tetap utuh
    assert HasilEkstraksi.objects.filter(pk=he_approved.pk).exists()
    assert UserStory.objects.filter(pk=us_approved.pk).exists()
    assert HasilEkstraksi.objects.filter(pk=he_llm.pk).exists()

    u_kosong.refresh_from_db()
    assert u_kosong.status_filter == Ulasan.StatusFilter.LOLOS


def test_command_extract_reviews_ganti_aturan_mengekstrak_ulang_dengan_llm():
    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    u = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login aja GK bisa', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    HasilEkstraksi.objects.create(
        ulasan=u, teks_what='login aja GK bisa', skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )

    out = StringIO()
    with patch('extraction.services.registry.get_ekstraktor', return_value=_FakeLLMEkstraktor()):
        call_command('extract_reviews', ganti_aturan=True, stdout=out)

    hasil_baru = HasilEkstraksi.objects.get(ulasan=u)
    assert hasil_baru.nama_ekstraktor == 'kampus'
    assert hasil_baru.skor_confidence == Decimal('0.9200')
    assert 'stabil' in hasil_baru.teks_what


def test_pipeline_view_tampilkan_ekstraktor_aktif_dan_peringatan_aturan(client):
    re_user = User.objects.create_user(
        username='re_ext_info', email='re_ext@katawarga.test', password='Password123!',
        role=User.RolePengguna.REQUIREMENTS_ENGINEER, is_active=True,
    )
    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    u = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login error terus', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    HasilEkstraksi.objects.create(
        ulasan=u, teks_what='login error terus', skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )

    client.force_login(re_user)
    html = client.get(reverse('extraction:pipeline')).content.decode('utf-8')
    assert 'Ekstraktor aktif' in html
    assert '--ganti-aturan' in html


def test_run_pipeline_ganti_aturan_menolak_ekstraktor_aturan_dan_tidak_hapus_data():
    from django.core.management.base import CommandError

    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    u = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login gagal', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    he = HasilEkstraksi.objects.create(
        ulasan=u, teks_what='login gagal', skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )

    with pytest.raises(CommandError, match='ekstraktor LLM'):
        call_command('run_pipeline', skip_scrape=True, extractor='aturan', ganti_aturan=True, stdout=StringIO())

    assert HasilEkstraksi.objects.filter(pk=he.pk).exists()


def test_run_pipeline_ganti_aturan_end_to_end_panggil_isi_jenis_dan_buat_cluster_llm():
    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    u = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login aja GK bisa', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    he_lama = HasilEkstraksi.objects.create(
        ulasan=u, teks_what='login aja GK bisa', skor_confidence=Decimal('0.6000'), nama_ekstraktor='aturan',
    )
    c_lama = Cluster.objects.create(aplikasi=app, nama_topik='Lama aturan', jumlah_anggota=1)
    ClusterAnggota.objects.create(cluster=c_lama, hasil_ekstraksi=he_lama)

    dipanggil_jenis = []

    def fake_isi_jenis(provider=None, aplikasi_pkg=None):
        dipanggil_jenis.append((provider, aplikasi_pkg))

    out = StringIO()
    with (
        patch('extraction.services.registry.get_ekstraktor', return_value=_FakeLLMEkstraktor()),
        patch('extraction.services.jenis.isi_jenis', side_effect=fake_isi_jenis),
        patch('extraction.services.nama_cluster.namai_cluster'),
    ):
        call_command(
            'run_pipeline',
            skip_scrape=True,
            extractor='kampus',
            metode='tfidf',
            ganti_aturan=True,
            stdout=out,
        )

    assert not HasilEkstraksi.objects.filter(pk=he_lama.pk).exists()
    assert not Cluster.objects.filter(pk=c_lama.pk).exists()
    assert dipanggil_jenis == [('kampus', None)]
    he_baru = HasilEkstraksi.objects.get(ulasan=u)
    assert he_baru.nama_ekstraktor == 'kampus'
    assert Cluster.objects.filter(aplikasi=app).count() == 1


def test_get_llm_client_otomatis_ikuti_ekstraktor_kampus_bila_provider_kosong(settings):
    from extraction.services.llm import OpenAICompatClient, get_llm_client

    settings.EXTRACTION = {**settings.EXTRACTION, 'ekstraktor': 'kampus'}
    settings.LLM_KAMPUS = {
        **settings.LLM_KAMPUS,
        'base_url': 'http://192.168.88.237:11434/v1',
        'model': 'qwen3:14b',
    }
    client = get_llm_client()
    assert isinstance(client, OpenAICompatClient)
    assert client.model == 'qwen3:14b'
