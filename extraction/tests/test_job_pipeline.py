"""
TDD tests untuk eksekusi background tombol 'Jalankan Ekstraksi' (JobPipeline):
- POST /ekstraksi/jalankan/ langsung membuat JobPipeline BERJALAN, meluncurkan worker terisolasi
  setelah commit transaksi, dan mengembalikan 302 tanpa memblokir Gunicorn/Cloudflare.
- Lock berbasis DB (JobPipeline BERJALAN) mencegah dua klik paralel lintas worker Gunicorn.
- Job stale (> batas waktu) otomatis dibersihkan menjadi GAGAL agar tidak mengunci permanen.
- `eksekusi_job()` menjalankan 4 tahap (extract -> klasifikasi -> cluster -> namai), memperbarui
  tahap per langkah, mencatat SELESAI atau GAGAL + NotifikasiPipeline.
- Endpoint GET /ekstraksi/status/ mengembalikan partial HTMX (dengan HX-Refresh: true saat job
  yang dipantau selesai) atau JSON status, dan menolak PO/Developer (403).
"""
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from accounts.models import User


pytestmark = pytest.mark.django_db


def _user(username, role):
    return User.objects.create_user(
        username=username,
        email=f"{username}@katawarga.test",
        password="Password123!",
        role=role,
        is_active=True,
    )


def test_post_jalankan_ekstraksi_buat_job_background_dan_blokir_paralel(client):
    from extraction.models import JobPipeline

    re_user = _user("re_bg", User.RolePengguna.REQUIREMENTS_ENGINEER)
    client.force_login(re_user)

    diluncurkan = []
    with patch("extraction.services.job_pipeline.luncurkan_subprocess", side_effect=diluncurkan.append):
        r1 = client.post(reverse("extraction:run_pipeline"))
        assert r1.status_code == 302

        # Job tercatat di DB dengan status BERJALAN
        job = JobPipeline.objects.get()
        assert job.status == JobPipeline.Status.BERJALAN
        assert job.dipicu_oleh == re_user
        assert diluncurkan == [job.pk]

        # Klik kedua saat job masih BERJALAN: tidak membuat job kedua dan tidak meluncurkan subprocess
        r2 = client.post(reverse("extraction:run_pipeline"))
        assert r2.status_code == 302
        assert JobPipeline.objects.count() == 1
        assert diluncurkan == [job.pk]


def test_stale_job_otomatis_dibersihkan_sehingga_tidak_mengunci_permanen():
    from extraction.models import JobPipeline
    from extraction.services import job_pipeline

    re_user = _user("re_stale", User.RolePengguna.REQUIREMENTS_ENGINEER)
    lama = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        tahap=JobPipeline.Tahap.CLUSTERING,
        dipicu_oleh=re_user,
    )
    # Mundurkan diperbarui_pada melebihi batas stale
    JobPipeline.objects.filter(pk=lama.pk).update(
        diperbarui_pada=timezone.now() - timedelta(hours=2)
    )

    diluncurkan = []
    baru, sudah_berjalan = job_pipeline.mulai_job(
        user=re_user,
        peluncur=diluncurkan.append,
    )

    lama.refresh_from_db()
    assert lama.status == JobPipeline.Status.GAGAL
    assert "stale" in lama.pesan_error.lower() or "batas waktu" in lama.pesan_error.lower()
    assert sudah_berjalan is False
    assert baru.pk != lama.pk
    assert baru.status == JobPipeline.Status.BERJALAN
    assert diluncurkan == [baru.pk]


def test_eksekusi_job_sukses_dan_peringatan_non_kritis_tetap_selesai():
    from extraction.models import JobPipeline
    from extraction.services.job_pipeline import eksekusi_job

    job = JobPipeline.objects.create(status=JobPipeline.Status.BERJALAN)
    urutan = []

    def fake_cmd(nama, *args, **kwargs):
        urutan.append(nama)
        if nama == "klasifikasi_jenis":
            raise RuntimeError("kuota sementara habis")

    hasil = eksekusi_job(job.pk, command_runner=fake_cmd)
    hasil.refresh_from_db()

    assert urutan == ["extract_reviews", "klasifikasi_jenis", "cluster_reviews", "namai_cluster"]
    assert hasil.status == JobPipeline.Status.SELESAI
    assert hasil.tahap == JobPipeline.Tahap.SELESAI
    assert "Proses ekstraksi selesai" in hasil.ringkasan
    assert "Klasifikasi jenis" in hasil.peringatan
    assert hasil.selesai_pada is not None
    assert hasil.pid is not None


def test_eksekusi_job_gagal_catat_error_dan_buat_notifikasi_re():
    from extraction.models import JobPipeline, NotifikasiPipeline
    from extraction.services.job_pipeline import eksekusi_job

    job = JobPipeline.objects.create(status=JobPipeline.Status.BERJALAN)

    def fake_cmd(nama, *args, **kwargs):
        if nama == "cluster_reviews":
            raise CommandError("Embedding gagal: 429")

    hasil = eksekusi_job(job.pk, command_runner=fake_cmd)
    hasil.refresh_from_db()

    assert hasil.status == JobPipeline.Status.GAGAL
    assert "Embedding gagal: 429" in hasil.pesan_error
    assert hasil.selesai_pada is not None

    notif = NotifikasiPipeline.objects.filter(dibaca=False).first()
    assert notif is not None
    assert "Embedding gagal: 429" in notif.pesan


def test_status_endpoint_htmx_polling_dan_refresh_saat_selesai_serta_rbac(client):
    from extraction.models import JobPipeline

    re_user = _user("re_poll", User.RolePengguna.REQUIREMENTS_ENGINEER)
    po_user = _user("po_poll", User.RolePengguna.PRODUCT_OWNER)
    status_url = reverse("extraction:pipeline_status")

    # PO ditolak 403
    client.force_login(po_user)
    assert client.get(status_url).status_code == 403

    # RE memantau job yang sedang berjalan -> partial HTMX tanpa HX-Refresh
    client.force_login(re_user)
    job = JobPipeline.objects.create(
        status=JobPipeline.Status.BERJALAN,
        tahap=JobPipeline.Tahap.CLUSTERING,
        dipicu_oleh=re_user,
    )
    r_run = client.get(f"{status_url}?pantau={job.pk}", HTTP_HX_REQUEST="true")
    assert r_run.status_code == 200
    assert "HX-Refresh" not in r_run
    body = r_run.content.decode("utf-8")
    assert "Pengelompokan cluster" in body
    assert f"pantau={job.pk}" in body

    # JSON response juga tersedia untuk integrasi/debug
    r_json = client.get(f"{status_url}?format=json")
    assert r_json.status_code == 200
    assert r_json.json()["status"] == "BERJALAN"
    assert r_json.json()["tahap"] == "CLUSTERING"

    # Setelah job SELESAI -> HX-Refresh: true dikirim agar halaman menyegarkan daftar cluster
    job.status = JobPipeline.Status.SELESAI
    job.tahap = JobPipeline.Tahap.SELESAI
    job.ringkasan = "Proses ekstraksi selesai"
    job.selesai_pada = timezone.now()
    job.save()

    r_done = client.get(f"{status_url}?pantau={job.pk}", HTTP_HX_REQUEST="true")
    assert r_done.status_code == 200
    assert r_done.headers.get("HX-Refresh") == "true"


def test_segarkan_koneksi_db_tidak_tutup_koneksi_dalam_transaksi_test():
    """Regresi CI PostgreSQL: jangan tutup koneksi saat berada di dalam transaksi atomic/TestCase."""
    from extraction.services.job_pipeline import _segarkan_koneksi_db

    class _FakeConn:
        def __init__(self, *, in_atomic_block, autocommit, configured_autocommit=True):
            self.in_atomic_block = in_atomic_block
            self.connection = object()
            self._autocommit = autocommit
            self.settings_dict = {"AUTOCOMMIT": configured_autocommit}
            self.closed_checked = 0

        def get_autocommit(self):
            return self._autocommit

        def close_if_unusable_or_obsolete(self):
            self.closed_checked += 1

    c_atomic = _FakeConn(in_atomic_block=True, autocommit=False)
    c_no_autocommit = _FakeConn(in_atomic_block=False, autocommit=False)
    c_normal = _FakeConn(in_atomic_block=False, autocommit=True)

    with patch(
        "extraction.services.job_pipeline.connections.all",
        return_value=[c_atomic, c_no_autocommit, c_normal],
    ):
        _segarkan_koneksi_db()

    assert c_atomic.closed_checked == 0
    assert c_no_autocommit.closed_checked == 0
    assert c_normal.closed_checked == 1
