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
from reviews.models import Aplikasi
from reviews.services import runner as scraping_runner

logger = logging.getLogger('extraction.pipeline')

PILIHAN_JUMLAH_SCRAPE = (100, 250, 500, 1000)
DEFAULT_JUMLAH_SCRAPE = 250
DEFAULT_STALE_DETIK = 5400  # 90 menit tanpa pembaruan tahap/heartbeat (aman untuk skala 1.000 ulasan/app)
DEFAULT_TAMPIL_SELESAI_DETIK = 900  # tampilkan banner selesai 15 menit terakhir


def normalisasi_opsi_pipeline(raw_data=None) -> dict:
    """Validasi & normalisasi parameter POST form pipeline (allow-list ketat)."""
    data = raw_data or {}
    if 'opsi_form' in data:
        raw_tarik = str(data.get('tarik_ulasan') or '').strip().lower()
        tarik_ulasan = raw_tarik in ('1', 'true', 'on', 'ya')
    else:
        tarik_ulasan = True

    try:
        jumlah = int(data.get('jumlah_scrape', DEFAULT_JUMLAH_SCRAPE))
    except (TypeError, ValueError):
        jumlah = DEFAULT_JUMLAH_SCRAPE
    if jumlah not in PILIHAN_JUMLAH_SCRAPE:
        jumlah = DEFAULT_JUMLAH_SCRAPE

    raw_app = str(data.get('aplikasi') or '').strip()
    aplikasi_pkg = []
    if raw_app:
        if Aplikasi.objects.filter(package_name=raw_app, aktif=True).exists():
            aplikasi_pkg = [raw_app]

    filter_bintang = str(data.get('filter_bintang') or '').strip().lower()
    skor_list = [1, 2, 3] if filter_bintang == 'keluhan' else []

    return {
        'tarik_ulasan': tarik_ulasan,
        'jumlah_scrape': jumlah,
        'aplikasi_pkg': aplikasi_pkg,
        'skor_list': skor_list,
    }


def _pastikan_aplikasi_aktif() -> None:
    """Pastikan minimal aplikasi target dari settings ter-seed bila tabel Aplikasi aktif kosong."""
    if Aplikasi.objects.filter(aktif=True).exists():
        return
    for t in getattr(settings, 'SCRAPER_TARGET_APPS', []):
        pkg = (t.get('package_name') or '').strip()
        if not pkg:
            continue
        Aplikasi.objects.update_or_create(
            package_name=pkg,
            defaults={
                'nama_aplikasi': t.get('nama_aplikasi') or pkg,
                'kategori': t.get('kategori', ''),
                'aktif': True,
            },
        )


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
    opsi: Optional[dict] = None,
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
            opsi=dict(opsi) if isinstance(opsi, dict) else {},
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


def _sentuh_heartbeat(job: JobPipeline) -> None:
    """Perbarui `diperbarui_pada` agar job panjang tidak dianggap stale."""
    _segarkan_koneksi_db()
    job.save(update_fields=['diperbarui_pada'])


def _set_tahap(job: JobPipeline, tahap: str) -> None:
    _segarkan_koneksi_db()
    job.tahap = tahap
    job.save(update_fields=['tahap', 'diperbarui_pada'])


def eksekusi_job(
    job_id: int,
    *,
    command_runner: Callable = call_command,
    scraper_runner: Optional[Callable] = None,
) -> JobPipeline:
    """Jalankan tahap pipeline (opsional scraping -> ekstrak -> klasifikasi -> cluster -> namai) untuk `JobPipeline`."""
    pipeline_service.siapkan_log_pipeline()
    _segarkan_koneksi_db()
    job = JobPipeline.objects.get(pk=job_id)
    job.pid = os.getpid()
    job.save(update_fields=['pid', 'diperbarui_pada'])

    opsi = job.opsi if isinstance(job.opsi, dict) else {}
    tarik_ulasan = bool(opsi.get('tarik_ulasan', False))
    aplikasi_pkg = [p for p in (opsi.get('aplikasi_pkg') or []) if isinstance(p, str) and p.strip()]
    skor_list = [int(s) for s in (opsi.get('skor_list') or []) if str(s).isdigit() and 1 <= int(s) <= 5]
    try:
        jumlah_scrape = int(opsi.get('jumlah_scrape') or DEFAULT_JUMLAH_SCRAPE)
    except (TypeError, ValueError):
        jumlah_scrape = DEFAULT_JUMLAH_SCRAPE
    if jumlah_scrape not in PILIHAN_JUMLAH_SCRAPE:
        jumlah_scrape = DEFAULT_JUMLAH_SCRAPE

    peringatan = []
    scrape_baru = 0
    scrape_lolos = 0
    scrape_gagal = []
    try:
        if tarik_ulasan:
            _set_tahap(job, JobPipeline.Tahap.SCRAPING)
            _pastikan_aplikasi_aktif()
            qs_app = Aplikasi.objects.filter(aktif=True).order_by('id')
            if aplikasi_pkg:
                qs_app = qs_app.filter(package_name__in=aplikasi_pkg)
            daftar_app = list(qs_app)
            fn_scrape = scraper_runner or scraping_runner.jalankan_scraping_aplikasi
            jumlah_per_skor = (
                max(1, (jumlah_scrape + len(skor_list) - 1) // len(skor_list))
                if skor_list
                else jumlah_scrape
            )
            for app in daftar_app:
                _sentuh_heartbeat(job)
                sub, _, err = fn_scrape(
                    app,
                    jumlah=jumlah_per_skor,
                    cfg=settings.SCRAPING,
                    skor_list=skor_list or None,
                    atomic_per_app=True,
                )
                scrape_baru += sub.baru
                scrape_lolos += sub.lolos
                if err is not None:
                    scrape_gagal.append(app.nama_aplikasi)
                    pesan_app = f'Scraping {app.nama_aplikasi} gagal ({err}); aplikasi lain tetap diproses.'
                    logger.warning('JobPipeline #%s: %s', job.pk, pesan_app)
                    peringatan.append(pesan_app)
                    pipeline_service.buat_notifikasi(
                        judul=f'Scraping {app.nama_aplikasi} gagal',
                        pesan=str(err),
                        tingkat=NotifikasiPipeline.Tingkat.ERROR,
                        tahap=NotifikasiPipeline.Tahap.SCRAPING,
                        aplikasi=app,
                    )

        _set_tahap(job, JobPipeline.Tahap.EKSTRAKSI)
        ekstrak_kw = {'app': aplikasi_pkg} if aplikasi_pkg else {}
        command_runner('extract_reviews', **ekstrak_kw)

        _set_tahap(job, JobPipeline.Tahap.KLASIFIKASI)
        try:
            command_runner('klasifikasi_jenis', **ekstrak_kw)
        except Exception as exc:  # noqa: BLE001 — gagal klasifikasi tidak memblokir clustering
            logger.exception('JobPipeline #%s: klasifikasi_jenis gagal', job.pk)
            peringatan.append(
                f'Klasifikasi jenis (bug/fitur) belum selesai ({type(exc).__name__}); dapat dijalankan ulang nanti.'
            )

        _set_tahap(job, JobPipeline.Tahap.CLUSTERING)
        command_runner('cluster_reviews', bangun_ulang=True)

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
        if tarik_ulasan:
            ringkas_dasar = (
                f'Proses ekstraksi selesai: +{scrape_baru} ulasan baru '
                f'({scrape_lolos} lolos filter) diekstrak dan dikelompokkan'
            )
            job.ringkasan = (
                f'{ringkas_dasar} dengan catatan peringatan.'
                if peringatan
                else f'{ringkas_dasar}.'
            )
        else:
            job.ringkasan = (
                'Proses ekstraksi selesai dengan catatan peringatan.'
                if peringatan
                else 'Proses ekstraksi selesai'
            )
        job.selesai_pada = timezone.now()
        job.save(update_fields=['status', 'tahap', 'ringkasan', 'peringatan', 'selesai_pada', 'diperbarui_pada'])
        logger.info(
            'JobPipeline #%s selesai (scrape_baru=%s scrape_gagal=%s peringatan=%s)',
            job.pk, scrape_baru, len(scrape_gagal), len(peringatan),
        )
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
