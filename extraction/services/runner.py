"""
Menjalankan ekstraksi atas ulasan yang lolos filter dan belum punya hasil (FR-EKS-06).

- Idempoten: hanya memproses ulasan LOLOS yang belum punya HasilEkstraksi.
- Kegagalan pada satu ulasan dicatat dan dilewati; pipeline tetap jalan (graceful degradation).
- Ulasan yang tidak menghasilkan apa pun ditandai DIBUANG, sehingga O-1 terpenuhi
  ("punya hasil ekstraksi atau status filter tercatat").
"""
import logging
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from extraction.models import Cluster, ClusterAnggota, GalatEkstraksi, HasilEkstraksi
from reviews.models import Ulasan

logger = logging.getLogger('extraction.pipeline')


def bersihkan_hasil_aturan(*, aplikasi_pkg=None, dry_run=False):
    """
    Hapus hasil ekstraksi baseline `aturan` (skor 0.60) beserta cluster & UserStory
    belum-disetujui yang hanya berisi hasil `aturan`, agar ulasan bisa diekstrak ulang
    memakai LLM (Gemini/Kampus).

    Aman:
    - TIDAK menyentuh UserStory berstatus DISETUJUI (sudah masuk Sprint Backlog) maupun clusternya.
    - TIDAK menyentuh hasil ekstraksi LLM (`gemini`/`kampus`).
    - Membuka kembali ulasan berstatus `tanpa kebutuhan` agar LLM ikut mengevaluasinya.
    """
    from stories.models import UserStory

    protected_cluster_ids = set(
        UserStory.objects.filter(status_persetujuan=UserStory.StatusPersetujuan.DISETUJUI)
        .values_list('cluster_id', flat=True)
    )

    aturan_qs = HasilEkstraksi.objects.filter(nama_ekstraktor='aturan')
    if aplikasi_pkg:
        aturan_qs = aturan_qs.filter(ulasan__aplikasi__package_name__in=aplikasi_pkg)
    if protected_cluster_ids:
        aturan_qs = aturan_qs.exclude(cluster_set__cluster_id__in=protected_cluster_ids)
    aturan_ids = list(aturan_qs.values_list('pk', flat=True))

    kandidat_cluster_ids = set(
        ClusterAnggota.objects.filter(hasil_ekstraksi_id__in=aturan_ids)
        .exclude(cluster_id__in=protected_cluster_ids)
        .values_list('cluster_id', flat=True)
    )
    # Pertahankan cluster bila masih punya anggota non-aturan (mis. dari LLM)
    cluster_punya_llm = set(
        ClusterAnggota.objects.filter(cluster_id__in=kandidat_cluster_ids)
        .exclude(hasil_ekstraksi_id__in=aturan_ids)
        .values_list('cluster_id', flat=True)
    )
    cluster_hapus_ids = sorted(kandidat_cluster_ids - cluster_punya_llm)
    story_hapus_ids = list(
        UserStory.objects.filter(cluster_id__in=cluster_hapus_ids)
        .exclude(status_persetujuan=UserStory.StatusPersetujuan.DISETUJUI)
        .values_list('pk', flat=True)
    )

    ulasan_kosong_qs = Ulasan.objects.filter(
        alasan_filter=Ulasan.AlasanFilter.TANPA_KEBUTUHAN,
        hasil_ekstraksi_set__isnull=True,
    )
    if aplikasi_pkg:
        ulasan_kosong_qs = ulasan_kosong_qs.filter(aplikasi__package_name__in=aplikasi_pkg)
    ulasan_dibuka = ulasan_kosong_qs.count()

    if not dry_run:
        with transaction.atomic():
            if story_hapus_ids:
                UserStory.objects.filter(pk__in=story_hapus_ids).delete()
            if cluster_hapus_ids:
                Cluster.objects.filter(pk__in=cluster_hapus_ids).delete()
            if aturan_ids:
                HasilEkstraksi.objects.filter(pk__in=aturan_ids).delete()
            if ulasan_dibuka:
                ulasan_kosong_qs.update(
                    status_filter=Ulasan.StatusFilter.LOLOS,
                    alasan_filter='',
                )

    return {
        'hasil_dihapus': len(aturan_ids),
        'cluster_dihapus': len(cluster_hapus_ids),
        'story_dihapus': len(story_hapus_ids),
        'ulasan_dibuka': ulasan_dibuka,
    }


@dataclass
class Ringkasan:
    diproses: int = 0      # ulasan yang dicoba
    hasil: int = 0         # baris HasilEkstraksi yang dibuat (atau akan, pada dry-run)
    tanpa_hasil: int = 0   # ulasan tanpa hasil, ditandai DIBUANG
    gagal: int = 0         # ulasan yang memicu error ekstraktor (dibiarkan untuk percobaan berikutnya)


def _kandidat(aplikasi_pkg=None, bintang_min=None, bintang_maks=None):
    qs = Ulasan.objects.filter(
        status_filter=Ulasan.StatusFilter.LOLOS, hasil_ekstraksi_set__isnull=True,
    ).order_by('id')
    if aplikasi_pkg:
        qs = qs.filter(aplikasi__package_name__in=aplikasi_pkg)
    if bintang_min is not None:
        qs = qs.filter(skor_bintang__gte=bintang_min)
    if bintang_maks is not None:
        qs = qs.filter(skor_bintang__lte=bintang_maks)
    return qs


def ekstrak_ulasan_baru(ekstraktor, *, batas=None, aplikasi_pkg=None, batch_size=100, dry_run=False,
                        bintang_min=None, bintang_maks=None):
    ringkasan = Ringkasan()
    terakhir_id = 0
    sisa = batas
    while sisa is None or sisa > 0:
        ukuran = batch_size if sisa is None else min(batch_size, sisa)
        batch = list(_kandidat(aplikasi_pkg, bintang_min, bintang_maks).filter(id__gt=terakhir_id).select_related('aplikasi')[:ukuran])
        if not batch:
            break
        terakhir_id = batch[-1].id
        if sisa is not None:
            sisa -= len(batch)

        baru, kosong, galat = [], [], []
        daftar_hasil = ekstraktor.ekstrak_batch([u.isi_ulasan for u in batch])
        meta = dict(nama_ekstraktor=ekstraktor.nama, model_llm=ekstraktor.model,
                    versi_prompt=ekstraktor.versi_prompt)
        for ulasan, daftar in zip(batch, daftar_hasil):
            ringkasan.diproses += 1
            if isinstance(daftar, Exception):  # error satu ulasan tidak boleh menghentikan pipeline
                ringkasan.gagal += 1
                logger.error('ulasan=%s ekstraksi gagal: %s: %s', ulasan.id, type(daftar).__name__, daftar)
                galat.append(GalatEkstraksi(ulasan=ulasan, jenis=type(daftar).__name__,
                                            pesan=str(daftar)[:1000], nama_ekstraktor=ekstraktor.nama,
                                            versi_prompt=ekstraktor.versi_prompt))
                continue
            if not daftar:
                ringkasan.tanpa_hasil += 1
                kosong.append(ulasan.id)
                continue
            for h in daftar:
                baru.append(HasilEkstraksi(
                    ulasan=ulasan, teks_who=h.who, teks_what=h.what, teks_why=h.why,
                    skor_confidence=Decimal(str(round(max(0.0, min(1.0, h.confidence)), 4))),
                    kalimat_user_story=h.user_story, evidence=h.evidence, evidence_why=h.evidence_why,
                    sentimen=h.sentimen,
                    status_validasi=HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI, **meta,
                ))
            ringkasan.hasil += len(daftar)
        for idx, jenis, pesan in ekstraktor.ambil_galat():
            galat.append(GalatEkstraksi(ulasan=batch[idx] if idx is not None else None, jenis=jenis,
                                        pesan=pesan[:1000], nama_ekstraktor=ekstraktor.nama,
                                        versi_prompt=ekstraktor.versi_prompt))

        if not dry_run:
            with transaction.atomic():
                if baru:
                    HasilEkstraksi.objects.bulk_create(baru)
                if galat:
                    GalatEkstraksi.objects.bulk_create(galat)
                if kosong:
                    Ulasan.objects.filter(id__in=kosong).update(
                        status_filter=Ulasan.StatusFilter.DIBUANG,
                        alasan_filter=Ulasan.AlasanFilter.TANPA_KEBUTUHAN,
                    )
    return ringkasan
