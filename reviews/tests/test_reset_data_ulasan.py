"""
TDD tests untuk management command `reset_data_ulasan` (Q6):
- Wajib `--konfirmasi` (tanpa flag menolak dengan CommandError agar tidak terhapus tak sengaja).
- `--dry-run` menghitung seluruh objek tanpa menghapus apa pun.
- `--konfirmasi` menghapus data pipeline (Ulasan s.d. BacklogItem, RiwayatScraping, NotifikasiPipeline, JobPipeline)
  dan MEMPERTAHANKAN akun User serta daftar Aplikasi.
"""
from datetime import date
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.models import User
from backlog.models import BacklogItem
from extraction.models import (
    Cluster, ClusterAnggota, GalatEkstraksi, HasilEkstraksi, JobPipeline, LogValidasi, NotifikasiPipeline,
)
from reviews.models import Aplikasi, RiwayatScraping, Ulasan
from stories.models import UserStory


pytestmark = pytest.mark.django_db


def _siapkan_data_lengkap():
    user = User.objects.create_user(
        username='re_reset_test',
        email='re_reset@katawarga.test',
        password='Password123!',
        role=User.RolePengguna.REQUIREMENTS_ENGINEER,
        is_active=True,
    )
    app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    ulasan = Ulasan.objects.create(
        aplikasi=app, isi_ulasan='login selalu gagal padahal password benar',
        tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
    )
    he = HasilEkstraksi.objects.create(
        ulasan=ulasan, teks_who='wajib pajak', teks_what='melakukan login lancar',
        skor_confidence=Decimal('0.9000'), nama_ekstraktor='gemini',
    )
    GalatEkstraksi.objects.create(ulasan=ulasan, jenis='LLMError', pesan='contoh')
    cluster = Cluster.objects.create(aplikasi=app, nama_topik='Login gagal', jumlah_anggota=1)
    ClusterAnggota.objects.create(cluster=cluster, hasil_ekstraksi=he)
    LogValidasi.objects.create(
        objek_jenis=LogValidasi.Objek.CLUSTER, objek_id=cluster.pk,
        aksi=LogValidasi.Aksi.SETUJUI, pengguna=user,
    )
    story = UserStory.objects.create(
        cluster=cluster, peran='wajib pajak', kebutuhan='login lancar',
        status_persetujuan=UserStory.StatusPersetujuan.DISETUJUI,
    )
    BacklogItem.objects.create(user_story=story)
    RiwayatScraping.objects.create(aplikasi=app, jumlah_baru=1)
    NotifikasiPipeline.objects.create(judul='uji', pesan='detail', aplikasi=app)
    JobPipeline.objects.create(status=JobPipeline.Status.SELESAI, dipicu_oleh=user)
    return user, app


def test_reset_data_ulasan_menolak_tanpa_konfirmasi_dan_aman_saat_dry_run():
    _siapkan_data_lengkap()

    with pytest.raises(CommandError, match='--konfirmasi'):
        call_command('reset_data_ulasan', stdout=StringIO())

    assert Ulasan.objects.count() == 1
    assert BacklogItem.objects.count() == 1

    out = StringIO()
    call_command('reset_data_ulasan', dry_run=True, stdout=out)
    assert 'dry-run' in out.getvalue().lower()
    assert Ulasan.objects.count() == 1
    assert Cluster.objects.count() == 1
    assert UserStory.objects.count() == 1
    assert BacklogItem.objects.count() == 1


def test_reset_data_ulasan_konfirmasi_hapus_semua_data_pipeline_dan_pertahankan_user_aplikasi():
    user, app = _siapkan_data_lengkap()

    out = StringIO()
    call_command('reset_data_ulasan', konfirmasi=True, stdout=out)

    # Semua data pipeline & turunannya bersih
    assert BacklogItem.objects.count() == 0
    assert UserStory.objects.count() == 0
    assert ClusterAnggota.objects.count() == 0
    assert Cluster.objects.count() == 0
    assert HasilEkstraksi.objects.count() == 0
    assert GalatEkstraksi.objects.count() == 0
    assert LogValidasi.objects.count() == 0
    assert Ulasan.objects.count() == 0
    assert RiwayatScraping.objects.count() == 0
    assert NotifikasiPipeline.objects.count() == 0
    assert JobPipeline.objects.count() == 0

    # Akun user & daftar Aplikasi 100% dipertahankan
    assert User.objects.filter(pk=user.pk).exists()
    assert Aplikasi.objects.filter(pk=app.pk).exists()
