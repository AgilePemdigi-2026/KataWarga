"""
Layanan deteksi dan penggabungan Aplikasi duplikat (mis. dua entri M-Pajak dengan package_name berbeda).
"""
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.db.models import Count

from reviews.models import Aplikasi, Ulasan


def normalisasi_nama_aplikasi(nama: str) -> str:
    """Normalisasi nama aplikasi (lowercase, alfanumerik saja) untuk mendeteksi duplikat seperti M-Pajak / M Pajak."""
    return "".join(ch for ch in str(nama or "").lower() if ch.isalnum())


def _package_kanonik_set() -> set:
    return {
        (spec.get("package_name") or "").strip()
        for spec in getattr(settings, "SCRAPER_TARGET_APPS", [])
        if (spec.get("package_name") or "").strip()
    }


@dataclass
class HasilGabung:
    sumber_pkg: str
    tujuan_pkg: str
    nama_aplikasi: str
    ulasan_dipindah: int
    ulasan_duplikat_dihapus: int
    cluster_dipindah: int
    dry_run: bool


def temukan_duplikat_aplikasi():
    """
    Kembalikan daftar pasangan `(sumber, tujuan)` untuk aplikasi yang memiliki nama ternormalisasi sama.
    Prioritas pilihan `tujuan` (kanonik):
      1. Terdaftar di `settings.SCRAPER_TARGET_APPS`
      2. Jumlah ulasan terbanyak
      3. ID terkecil
    """
    kanonik_pkgs = _package_kanonik_set()
    grup = {}
    apps = Aplikasi.objects.annotate(jml_ulasan=Count("ulasan_set")).order_by("pk")
    for app in apps:
        kunci = normalisasi_nama_aplikasi(app.nama_aplikasi)
        if not kunci:
            continue
        grup.setdefault(kunci, []).append(app)

    rencana = []
    for daftar in grup.values():
        if len(daftar) < 2:
            continue
        urut = sorted(
            daftar,
            key=lambda a: (
                0 if a.package_name in kanonik_pkgs else 1,
                -int(getattr(a, "jml_ulasan", 0) or 0),
                a.pk,
            ),
        )
        tujuan = urut[0]
        for sumber in urut[1:]:
            rencana.append((sumber, tujuan))
    return rencana


def gabung_aplikasi(sumber: Aplikasi, tujuan: Aplikasi, *, dry_run: bool = False) -> HasilGabung:
    """
    Pindahkan seluruh Ulasan (kecuali yang `review_id`-nya sudah ada di tujuan) dan Cluster
    dari `sumber` ke `tujuan`, lalu hapus `sumber`. Aman dijalankan dengan `dry_run=True`.
    """
    if sumber.pk == tujuan.pk:
        raise ValueError("Aplikasi sumber dan tujuan tidak boleh sama.")

    from extraction.models import Cluster

    existing_review_ids = set(
        Ulasan.objects.filter(aplikasi=tujuan, review_id__isnull=False)
        .values_list("review_id", flat=True)
    )
    qs_duplikat = (
        Ulasan.objects.filter(aplikasi=sumber, review_id__in=existing_review_ids)
        if existing_review_ids
        else Ulasan.objects.none()
    )
    jml_duplikat = qs_duplikat.count()
    total_sumber = Ulasan.objects.filter(aplikasi=sumber).count()
    jml_pindah = total_sumber - jml_duplikat
    jml_cluster = Cluster.objects.filter(aplikasi=sumber).count()

    if not dry_run:
        with transaction.atomic():
            if jml_duplikat:
                qs_duplikat.delete()
            Ulasan.objects.filter(aplikasi=sumber).update(aplikasi=tujuan)
            Cluster.objects.filter(aplikasi=sumber).update(aplikasi=tujuan)
            sumber.delete()

    return HasilGabung(
        sumber_pkg=sumber.package_name,
        tujuan_pkg=tujuan.package_name,
        nama_aplikasi=tujuan.nama_aplikasi,
        ulasan_dipindah=jml_pindah,
        ulasan_duplikat_dihapus=jml_duplikat,
        cluster_dipindah=jml_cluster,
        dry_run=dry_run,
    )


def gabung_semua_duplikat(*, dry_run: bool = False):
    """Deteksi dan gabungkan seluruh pasangan Aplikasi duplikat secara otomatis."""
    return [
        gabung_aplikasi(sumber, tujuan, dry_run=dry_run)
        for sumber, tujuan in temukan_duplikat_aplikasi()
    ]
