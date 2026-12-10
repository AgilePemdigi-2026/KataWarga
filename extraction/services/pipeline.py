"""
Orkestrasi pipeline end-to-end KataWarga (Issue #23 / BL-05D, FR-EKS-01/09/10/11/12):
  scrape (per-app atomic) -> filter -> ekstrak -> klasifikasi jenis -> cluster -> namai cluster.

Prinsip keselamatan (§10):
- Kegagalan satu aplikasi pada tahap scraping diisolasi: data lama tetap utuh, aplikasi lain lanjut.
- Setiap kegagalan tahap mencatat log di `logs/pipeline.log` dan membuat `NotifikasiPipeline`
  yang ditampilkan ke Requirements Engineer di halaman Extraction Pipeline.
"""
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from django.conf import settings

from extraction.models import NotifikasiPipeline
from extraction.services import clustering, clustering_embedding, jenis, nama_cluster, registry, runner as extraction_runner
from reviews.models import Aplikasi
from reviews.services import runner as scraping_runner

logger = logging.getLogger('extraction.pipeline')


def siapkan_log_pipeline():
    """Pastikan logger pipeline menulis ke logs/pipeline.log."""
    if any(isinstance(h, logging.FileHandler) for h in logger.handlers):
        return
    log_dir = Path(settings.BASE_DIR) / 'logs'
    log_dir.mkdir(exist_ok=True)
    handler = logging.FileHandler(log_dir / 'pipeline.log', encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def buat_notifikasi(
    *,
    judul: str,
    pesan: str = '',
    tingkat: str = NotifikasiPipeline.Tingkat.ERROR,
    tahap: str = NotifikasiPipeline.Tahap.PIPELINE,
    aplikasi: Optional[Aplikasi] = None,
    dry_run: bool = False,
) -> Optional[NotifikasiPipeline]:
    if dry_run:
        return None
    return NotifikasiPipeline.objects.create(
        tingkat=tingkat,
        tahap=tahap,
        aplikasi=aplikasi,
        judul=judul[:200],
        pesan=(pesan or '')[:2000],
    )


@dataclass
class HasilPipeline:
    scraping_baru: int = 0
    scraping_gagal: List[str] = field(default_factory=list)
    aturan_dihapus: int = 0
    cluster_aturan_dihapus: int = 0
    story_aturan_dihapus: int = 0
    ekstraksi_diproses: int = 0
    ekstraksi_hasil: int = 0
    ekstraksi_gagal: int = 0
    cluster_baru: int = 0
    peringatan: List[str] = field(default_factory=list)
    galat: List[str] = field(default_factory=list)
    notifikasi_dibuat: int = 0

    @property
    def ada_galat(self) -> bool:
        return bool(self.scraping_gagal or self.ekstraksi_gagal or self.galat)


def jalankan_pipeline(
    *,
    skip_scrape: bool = False,
    aplikasi_pkg=None,
    jumlah_scrape: Optional[int] = None,
    ekstraktor_nama: Optional[str] = None,
    metode_cluster: Optional[str] = None,
    ganti_aturan: bool = False,
    dry_run: bool = False,
    checkpoint_parsial: bool = False,
    fetcher=None,
    sleep=None,
    sumber: str = 'manual',
) -> HasilPipeline:
    """Jalankan seluruh tahap pipeline secara terisolasi dan aman (graceful degradation)."""
    siapkan_log_pipeline()
    hasil = HasilPipeline()
    cfg_scrape = settings.SCRAPING
    cfg_ekstrak = settings.EXTRACTION
    cfg_cluster = settings.CLUSTERING

    nama_eks = ekstraktor_nama or cfg_ekstrak.get('ekstraktor', 'aturan')
    if ganti_aturan and nama_eks == 'aturan':
        raise ValueError('--ganti-aturan membutuhkan ekstraktor LLM (gemini atau kampus), bukan aturan.')

    # 1. SCRAPING + FILTER (isolasi per aplikasi, default atomic per-app)
    if not skip_scrape:
        qs_app = Aplikasi.objects.filter(aktif=True).order_by('id')
        if aplikasi_pkg:
            qs_app = qs_app.filter(package_name__in=aplikasi_pkg)
        daftar_app = list(qs_app)
        jumlah = jumlah_scrape or cfg_scrape['jumlah_default']

        for app in daftar_app:
            sub, _, err = scraping_runner.jalankan_scraping_aplikasi(
                app,
                jumlah=jumlah,
                cfg=cfg_scrape,
                dry_run=dry_run,
                atomic_per_app=not checkpoint_parsial,
                fetcher=fetcher,
                sleep=sleep,
            )
            hasil.scraping_baru += sub.baru
            if err is not None:
                hasil.scraping_gagal.append(app.nama_aplikasi)
                pesan = f'[{sumber}] Scraping {app.nama_aplikasi} ({app.package_name}) gagal: {err}'
                logger.error(pesan)
                if buat_notifikasi(
                    judul=f'Scraping {app.nama_aplikasi} gagal',
                    pesan=str(err),
                    tingkat=NotifikasiPipeline.Tingkat.ERROR,
                    tahap=NotifikasiPipeline.Tahap.SCRAPING,
                    aplikasi=app,
                    dry_run=dry_run,
                ):
                    hasil.notifikasi_dibuat += 1

    # 2. EKSTRAKSI WHO-WHAT-WHY
    try:
        ekstraktor = registry.get_ekstraktor(nama_eks)
        if ganti_aturan:
            if ekstraktor.nama == 'aturan':
                raise ValueError('--ganti-aturan membutuhkan ekstraktor LLM (gemini atau kampus), bukan aturan.')
            info_bersih = extraction_runner.bersihkan_hasil_aturan(
                aplikasi_pkg=aplikasi_pkg or None,
                dry_run=dry_run,
            )
            hasil.aturan_dihapus = info_bersih['hasil_dihapus']
            hasil.cluster_aturan_dihapus = info_bersih['cluster_dihapus']
            hasil.story_aturan_dihapus = info_bersih['story_dihapus']
            logger.info(
                '[%s] pembersihan aturan: hasil=%s cluster=%s story=%s ulasan_dibuka=%s dry_run=%s',
                sumber, info_bersih['hasil_dihapus'], info_bersih['cluster_dihapus'],
                info_bersih['story_dihapus'], info_bersih['ulasan_dibuka'], dry_run,
            )
        r_eks = extraction_runner.ekstrak_ulasan_baru(
            ekstraktor,
            aplikasi_pkg=aplikasi_pkg or None,
            batch_size=cfg_ekstrak.get('batch_size', 100),
            dry_run=dry_run,
        )
        hasil.ekstraksi_diproses = r_eks.diproses
        hasil.ekstraksi_hasil = r_eks.hasil
        hasil.ekstraksi_gagal = r_eks.gagal
        if r_eks.gagal:
            pesan = f'{r_eks.gagal} ulasan gagal diekstraksi ({ekstraktor.nama}).'
            logger.warning('[%s] %s', sumber, pesan)
            if buat_notifikasi(
                judul='Sebagian ekstraksi ulasan gagal',
                pesan=pesan,
                tingkat=NotifikasiPipeline.Tingkat.ERROR,
                tahap=NotifikasiPipeline.Tahap.EKSTRAKSI,
                dry_run=dry_run,
            ):
                hasil.notifikasi_dibuat += 1
    except Exception as exc:  # noqa: BLE001 — graceful degradation §10
        pesan = f'Tahap ekstraksi ({nama_eks}) gagal: {type(exc).__name__}: {exc}'
        logger.exception('[%s] %s', sumber, pesan)
        hasil.galat.append(pesan)
        if buat_notifikasi(
            judul='Tahap ekstraksi pipeline gagal',
            pesan=str(exc),
            tingkat=NotifikasiPipeline.Tingkat.ERROR,
            tahap=NotifikasiPipeline.Tahap.EKSTRAKSI,
            dry_run=dry_run,
        ):
            hasil.notifikasi_dibuat += 1

    # 3. KLASIFIKASI JENIS (khusus ekstraktor LLM; opsional & tidak memblokir clustering)
    if nama_eks in ('gemini', 'kampus') and not dry_run:
        try:
            jenis.isi_jenis(provider=nama_eks, aplikasi_pkg=aplikasi_pkg or None)
        except Exception as exc:  # noqa: BLE001
            pesan = f'Klasifikasi jenis dilewati karena galat: {type(exc).__name__}: {exc}'
            logger.warning('[%s] %s', sumber, pesan)
            hasil.peringatan.append(pesan)

    # 4. CLUSTERING (per-aplikasi, hasil berstatus MENUNGGU_VALIDASI)
    metode = metode_cluster or cfg_cluster.get('metode', 'embedding')
    try:
        if metode == 'tfidf':
            r_clu = clustering.kelompokkan_ekstraksi(dry_run=dry_run)
        else:
            r_clu = clustering_embedding.kelompokkan_embedding(dry_run=dry_run, bangun_ulang=ganti_aturan)
        hasil.cluster_baru = r_clu.cluster_baru
    except Exception as exc:  # noqa: BLE001
        pesan = f'Tahap clustering ({metode}) gagal: {type(exc).__name__}: {exc}'
        logger.exception('[%s] %s', sumber, pesan)
        hasil.galat.append(pesan)
        if buat_notifikasi(
            judul='Tahap clustering pipeline gagal',
            pesan=str(exc),
            tingkat=NotifikasiPipeline.Tingkat.ERROR,
            tahap=NotifikasiPipeline.Tahap.CLUSTERING,
            dry_run=dry_run,
        ):
            hasil.notifikasi_dibuat += 1

    # 5. PENAMAAN CLUSTER OTOMATIS (khusus LLM; bila gagal nama heuristik tetap dipakai)
    if nama_eks in ('gemini', 'kampus') and hasil.cluster_baru and not dry_run:
        try:
            nama_cluster.namai_cluster(provider=nama_eks)
        except Exception as exc:  # noqa: BLE001
            pesan = f'Penamaan cluster LLM dilewati: {type(exc).__name__}: {exc}'
            logger.warning('[%s] %s', sumber, pesan)
            hasil.peringatan.append(pesan)

    logger.info(
        'pipeline[%s] scrape_baru=%s scrape_gagal=%s ekstrak=%s/%s cluster_baru=%s galat=%s dry_run=%s',
        sumber, hasil.scraping_baru, len(hasil.scraping_gagal), hasil.ekstraksi_hasil,
        hasil.ekstraksi_diproses, hasil.cluster_baru, len(hasil.galat), dry_run,
    )
    return hasil
