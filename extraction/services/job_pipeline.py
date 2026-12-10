"""
Manajer eksekusi background untuk tombol 'Jalankan Ekstraksi' (anti-timeout 100s/120s).

Mengapa memakai tabel DB `JobPipeline` + subprocess terisolasi (bukan thread + LocMemCache):
- Di produksi (Coolify), Gunicorn berjalan dengan `--workers 3` (3 proses terpisah) dan
  `LocMemCache` bersifat per-proses. PostgreSQL menjadi satu-satunya sumber kebenaran lock
  dan status progres lintas seluruh worker.
- Proses `manage.py jalankan_job_pipeline <job_id>` berjalan terlepas dari worker HTTP
  sehingga tidak pernah dibunuh oleh Gunicorn `--timeout 120` atau proxy Cloudflare (~100s).
"""
import logging
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Callable, Optional, Tuple

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections, transaction
from django.utils import timezone

from extraction.models import JobPipeline, NotifikasiPipeline
from extraction.services import pipeline as pipeline_service

logger = logging.getLogger('extraction.pipeline')

DEFAULT_STALE_DETIK = 1800  # 30 menit tanpa pembaruan tahap -> dianggap stale (mis. container restart)
DEFAULT_TAMPIL_SELESAI_DETIK = 900  # tampilkan banner selesai 15 menit terakhir


def _batas_stale_detik() -> int:
    return int(getattr(settings, 'PIPELINE_JOB_STALE_DETIK', DEFAULT_STALE_DETIK))


def tandai_job_basi(batas_detik: Optional[int] = None) -> int:
    """Bersihkan job BERJALAN yang macet melewati batas waktu agar tidak mengunci permanen."""
    detik = batas_detik if batas_detik is not None else _batas_stale_detik()
    ambang = timezone.now() - timedelta(seconds=detik)
    now = timezone.now()
    return JobPipeline.objects.filter(
        status=JobPipeline.Status.BERJALAN,
        diperbarui_pada__lt=ambang,
    ).update(
        status=JobPipeline.Status.GAGAL,
        pesan_error='Proses terhenti atau melewati batas waktu (stale lock dibersihkan otomatis).',
        selesai_pada=now,
        diperbarui_pada=now,
    )


def luncurkan_subprocess(job_id: int) -> None:
    """Jalankan `manage.py jalankan_job_pipeline <job_id>` di proses terpisah dari Gunicorn."""
    base_dir = Path(settings.BASE_DIR)
    cmd = [sys.executable, str(base_dir / 'manage.py'), 'jalankan_job_pipeline', str(job_id)]
    kwargs = {
        'cwd': str(base_dir),
        'stdin': subprocess.DEVNULL,
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
        'close_fds': True,
    }
    if os.name == 'nt':
        kwargs['creationflags'] = (
            getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
            | getattr(subprocess, 'DETACHED_PROCESS', 0)
        )
    else:
        kwargs['start_new_session'] = True
    subprocess.Popen(cmd, **kwargs)


def mulai_job(
    *,
    user=None,
    peluncur: Optional[Callable[[int], None]] = None,
) -> Tuple[JobPipeline, bool]:
    """
    Buat `JobPipeline` baru secara atomik bila belum ada yang berjalan, lalu luncurkan worker.
    Mengembalikan `(job, sudah_berjalan)`.
    """
    pemicu = user if user and getattr(user, 'is_authenticated', False) else None
    with transaction.atomic():
        tandai_job_basi()
        aktif = (
            JobPipeline.objects.select_for_update()
            .filter(status=JobPipeline.Status.BERJALAN)
            .first()
        )
        if aktif is not None:
            return aktif, True

        job = JobPipeline.objects.create(
            status=JobPipeline.Status.BERJALAN,
            tahap=JobPipeline.Tahap.ANTRIAN,
            dipicu_oleh=pemicu,
        )

    # Diluncurkan SETELAH blok atomic selesai agar baris `job` sudah ter-commit di PostgreSQL
    # sebelum subprocess membaca `JobPipeline.objects.get(pk=job.pk)`.
    try:
        fn = peluncur or luncurkan_subprocess
        fn(job.pk)
    except Exception as exc:  # noqa: BLE001
        logger.exception('Gagal meluncurkan subprocess untuk JobPipeline #%s', job.pk)
        job.status = JobPipeline.Status.GAGAL
        job.pesan_error = f'Gagal meluncurkan proses latar belakang: {type(exc).__name__}: {exc}'[:2000]
        job.selesai_pada = timezone.now()
        job.save(update_fields=['status', 'pesan_error', 'selesai_pada', 'diperbarui_pada'])
        pipeline_service.buat_notifikasi(
            judul='Gagal memulai proses ekstraksi',
            pesan=job.pesan_error,
            tingkat=NotifikasiPipeline.Tingkat.ERROR,
            tahap=NotifikasiPipeline.Tahap.PIPELINE,
        )
    return job, False


def _segarkan_koneksi_db() -> None:
    """
    Segarkan koneksi DB yang usang/terputus di worker mandiri tanpa pernah menutup
    koneksi yang berada di dalam transaksi terbuka (mis. blok atomic atau TestCase PostgreSQL).
    """
    for conn in connections.all(initialized_only=True):
        if conn.in_atomic_block:
            continue
        if conn.connection is not None and conn.get_autocommit() != conn.settings_dict.get('AUTOCOMMIT', True):
            continue
        conn.close_if_unusable_or_obsolete()


def _set_tahap(job: JobPipeline, tahap: str) -> None:
    _segarkan_koneksi_db()
    job.tahap = tahap
    job.save(update_fields=['tahap', 'diperbarui_pada'])


def eksekusi_job(job_id: int, *, command_runner: Callable = call_command) -> JobPipeline:
    """Jalankan 4 tahap pipeline untuk `JobPipeline(pk=job_id)` sambil memperbarui progres di DB."""
    pipeline_service.siapkan_log_pipeline()
    _segarkan_koneksi_db()
    job = JobPipeline.objects.get(pk=job_id)
    job.pid = os.getpid()
    job.save(update_fields=['pid', 'diperbarui_pada'])

    peringatan = []
    try:
        _set_tahap(job, JobPipeline.Tahap.EKSTRAKSI)
        command_runner('extract_reviews')

        _set_tahap(job, JobPipeline.Tahap.KLASIFIKASI)
        try:
            command_runner('klasifikasi_jenis')
        except Exception as exc:  # noqa: BLE001 — gagal klasifikasi tidak memblokir clustering
            logger.exception('JobPipeline #%s: klasifikasi_jenis gagal', job.pk)
            peringatan.append(
                f'Klasifikasi jenis (bug/fitur) belum selesai ({type(exc).__name__}); dapat dijalankan ulang nanti.'
            )

        _set_tahap(job, JobPipeline.Tahap.CLUSTERING)
        command_runner('cluster_reviews')

        _set_tahap(job, JobPipeline.Tahap.PENAMAAN)
        try:
            command_runner('namai_cluster')
        except Exception as exc:  # noqa: BLE001 — gagal penamaan tetap pakai label heuristik
            logger.exception('JobPipeline #%s: namai_cluster gagal', job.pk)
            peringatan.append(
                f'Penamaan cluster oleh LLM belum selesai ({type(exc).__name__}); dapat dijalankan ulang nanti.'
            )
    except CommandError as exc:
        logger.warning('JobPipeline #%s gagal (CommandError): %s', job.pk, exc)
        _segarkan_koneksi_db()
        job.status = JobPipeline.Status.GAGAL
        job.pesan_error = str(exc)[:2000]
        job.peringatan = '\n'.join(peringatan)
        job.selesai_pada = timezone.now()
        job.save(update_fields=['status', 'pesan_error', 'peringatan', 'selesai_pada', 'diperbarui_pada'])
        pipeline_service.buat_notifikasi(
            judul='Proses ekstraksi gagal',
            pesan=str(exc),
            tingkat=NotifikasiPipeline.Tingkat.ERROR,
            tahap=NotifikasiPipeline.Tahap.PIPELINE,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception('JobPipeline #%s gagal tak terduga', job.pk)
        _segarkan_koneksi_db()
        job.status = JobPipeline.Status.GAGAL
        job.pesan_error = f'{type(exc).__name__}: {exc}'[:2000]
        job.peringatan = '\n'.join(peringatan)
        job.selesai_pada = timezone.now()
        job.save(update_fields=['status', 'pesan_error', 'peringatan', 'selesai_pada', 'diperbarui_pada'])
        pipeline_service.buat_notifikasi(
            judul='Galat tak terduga saat proses ekstraksi',
            pesan=job.pesan_error,
            tingkat=NotifikasiPipeline.Tingkat.ERROR,
            tahap=NotifikasiPipeline.Tahap.PIPELINE,
        )
    except BaseException as exc:
        # Tangkap SIGTERM / SystemExit agar lock BERJALAN tidak tertinggal menggantung
        logger.error('JobPipeline #%s dihentikan paksa (%s)', job.pk, type(exc).__name__)
        try:
            _segarkan_koneksi_db()
            job.status = JobPipeline.Status.GAGAL
            job.pesan_error = f'Proses dihentikan oleh sistem ({type(exc).__name__}).'
            job.selesai_pada = timezone.now()
            job.save(update_fields=['status', 'pesan_error', 'selesai_pada', 'diperbarui_pada'])
        except Exception:  # noqa: BLE001
            pass
        raise
    else:
        _segarkan_koneksi_db()
        job.status = JobPipeline.Status.SELESAI
        job.tahap = JobPipeline.Tahap.SELESAI
        job.peringatan = '\n'.join(peringatan)
        job.ringkasan = (
            'Proses ekstraksi selesai dengan catatan peringatan.'
            if peringatan
            else 'Proses ekstraksi selesai'
        )
        job.selesai_pada = timezone.now()
        job.save(update_fields=['status', 'tahap', 'ringkasan', 'peringatan', 'selesai_pada', 'diperbarui_pada'])
        logger.info('JobPipeline #%s selesai (peringatan=%s)', job.pk, len(peringatan))
    finally:
        _segarkan_koneksi_db()

    return job


def job_aktif() -> Optional[JobPipeline]:
    """Kembalikan job BERJALAN saat ini (setelah membersihkan job stale), atau None."""
    tandai_job_basi()
    return JobPipeline.objects.filter(status=JobPipeline.Status.BERJALAN).select_related('dipicu_oleh').first()


def job_terakhir_baru(detik: int = DEFAULT_TAMPIL_SELESAI_DETIK) -> Optional[JobPipeline]:
    """Kembalikan job terbaru yang baru selesai/gagal dalam rentang `detik` terakhir."""
    ambang = timezone.now() - timedelta(seconds=detik)
    return (
        JobPipeline.objects.exclude(status=JobPipeline.Status.BERJALAN)
        .filter(selesai_pada__gte=ambang)
        .select_related('dipicu_oleh')
        .first()
    )
