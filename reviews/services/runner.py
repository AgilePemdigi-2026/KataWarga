"""
Orkestrasi penarikan ulasan per aplikasi dengan kebijakan atomic (default) atau checkpoint parsial
serta pencatatan RiwayatScraping (Issue #55 / KW-09, FR-EKS-10/11).
"""
import logging

from django.db import transaction
from django.utils import timezone

from reviews.models import Aplikasi, RiwayatScraping
from reviews.services import ingest, scraper

logger = logging.getLogger('reviews.scraping')


def _ambil_checkpoint(batches):
    """Ambil reviewId paling baru (urutan pertama) sebagai penanda checkpoint keberhasilan."""
    for batch in batches:
        for item in batch:
            rid = (item.get('reviewId') or '').strip() if isinstance(item, dict) else ''
            if rid:
                return rid[:150]
    return ''


def jalankan_scraping_aplikasi(
    app: Aplikasi,
    *,
    jumlah: int,
    cfg: dict,
    skor_list=None,
    dry_run: bool = False,
    atomic_per_app: bool = True,
    fetcher=None,
    sleep=None,
):
    """
    Jalankan scraping untuk satu Aplikasi.

    - `atomic_per_app=True` (default): seluruh batch aplikasi ditarik terlebih dahulu lalu
      disimpan dalam SATU `transaction.atomic()`. Bila gagal di batch ke-N, batch 1..N-1 tidak
      ter-commit (data lama 100% utuh) dan status `RiwayatScraping` tercatat `GAGAL`.
    - `atomic_per_app=False`: tiap batch langsung disimpan secara idempoten (dedup `review_id`)
      sambil memperbarui `last_success_checkpoint`. Bila gagal di tengah jalan, status tercatat
      `PARSIAL` bila minimal satu batch berhasil, atau `GAGAL` bila nol batch berhasil.

    Mengembalikan tuple `(hasil: ingest.Hasil, riwayat: RiwayatScraping | None, error: ScrapingError | None)`.
    """
    mulai = timezone.now()
    kebijakan = (
        RiwayatScraping.Kebijakan.ATOMIC
        if atomic_per_app
        else RiwayatScraping.Kebijakan.CHECKPOINT
    )
    sub = ingest.Hasil()
    checkpoint = ''
    error_tertangkap = None
    skor_iter = list(skor_list) if skor_list else [None]

    extra_kw = {}
    if fetcher is not None:
        extra_kw['fetcher'] = fetcher
    if sleep is not None:
        extra_kw['sleep'] = sleep

    try:
        if atomic_per_app:
            semua_batch = []
            for skor in skor_iter:
                for batch in scraper.tarik_ulasan(
                    app.package_name,
                    jumlah=jumlah,
                    lang=cfg['lang'],
                    country=cfg['country'],
                    batch_size=cfg['batch_size'],
                    jeda=cfg['jeda_detik'],
                    max_retry=cfg['max_retry'],
                    backoff_dasar=cfg['backoff_dasar_detik'],
                    skor=skor,
                    **extra_kw,
                ):
                    semua_batch.append(batch)

            with transaction.atomic():
                for batch in semua_batch:
                    sub.tambah(ingest.simpan_batch(app, batch, dry_run=dry_run, cfg=cfg))
            checkpoint = _ambil_checkpoint(semua_batch)
        else:
            batch_berhasil = 0
            for skor in skor_iter:
                for batch in scraper.tarik_ulasan(
                    app.package_name,
                    jumlah=jumlah,
                    lang=cfg['lang'],
                    country=cfg['country'],
                    batch_size=cfg['batch_size'],
                    jeda=cfg['jeda_detik'],
                    max_retry=cfg['max_retry'],
                    backoff_dasar=cfg['backoff_dasar_detik'],
                    skor=skor,
                    **extra_kw,
                ):
                    sub.tambah(ingest.simpan_batch(app, batch, dry_run=dry_run, cfg=cfg))
                    batch_berhasil += 1
                    if not checkpoint:
                        checkpoint = _ambil_checkpoint([batch])
    except scraper.ScrapingError as exc:
        error_tertangkap = exc
        logger.error('app=%s kebijakan=%s gagal: %s', app.package_name, kebijakan, exc)

    if error_tertangkap is None:
        status = RiwayatScraping.Status.BERHASIL
    elif not atomic_per_app and sub.diterima > 0:
        status = RiwayatScraping.Status.PARSIAL
    else:
        status = RiwayatScraping.Status.GAGAL

    riwayat = None
    if not dry_run:
        riwayat = RiwayatScraping.objects.create(
            aplikasi=app,
            status=status,
            kebijakan=kebijakan,
            jumlah_diterima=sub.diterima,
            jumlah_baru=sub.baru,
            jumlah_duplikat=sub.duplikat,
            jumlah_lolos=sub.lolos,
            jumlah_dibuang=sub.dibuang,
            last_success_checkpoint=checkpoint,
            pesan_error=str(error_tertangkap or '')[:2000],
            selesai_pada=timezone.now(),
        )
        # Samakan mulai_pada jika diperlukan untuk audit durasi akurat
        if mulai and riwayat.mulai_pada != mulai:
            RiwayatScraping.objects.filter(pk=riwayat.pk).update(mulai_pada=mulai)
            riwayat.mulai_pada = mulai

    return sub, riwayat, error_tertangkap
