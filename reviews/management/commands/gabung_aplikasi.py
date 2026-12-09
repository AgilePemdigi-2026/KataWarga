"""
Management command: python manage.py gabung_aplikasi [--dry-run] [--sumber PKG --tujuan PKG]

Menggabungkan entri Aplikasi duplikat (mis. dua kartu M-Pajak dengan package_name berbeda)
ke entri kanonik tanpa kehilangan ulasan/cluster dan tanpa melanggar constraint unik review_id.
"""
from django.core.management.base import BaseCommand, CommandError

from reviews.models import Aplikasi
from reviews.services.aplikasi import gabung_aplikasi, gabung_semua_duplikat


class Command(BaseCommand):
    help = "Gabungkan aplikasi duplikat (otomatis berdasarkan nama, atau manual lewat --sumber & --tujuan)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--sumber",
            default=None,
            help="package_name aplikasi duplikat yang akan digabung dan dihapus.",
        )
        parser.add_argument(
            "--tujuan",
            default=None,
            help="package_name aplikasi kanonik tujuan.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Tampilkan rencana penggabungan tanpa mengubah basis data.",
        )

    def handle(self, *args, **opts):
        sumber_pkg = (opts.get("sumber") or "").strip()
        tujuan_pkg = (opts.get("tujuan") or "").strip()
        dry_run = bool(opts.get("dry_run"))

        if bool(sumber_pkg) ^ bool(tujuan_pkg):
            raise CommandError("Gunakan --sumber dan --tujuan secara bersamaan, atau kosongkan keduanya untuk mode otomatis.")

        if sumber_pkg and tujuan_pkg:
            try:
                sumber = Aplikasi.objects.get(package_name=sumber_pkg)
            except Aplikasi.DoesNotExist:
                raise CommandError(f"Aplikasi sumber '{sumber_pkg}' tidak ditemukan.")
            try:
                tujuan = Aplikasi.objects.get(package_name=tujuan_pkg)
            except Aplikasi.DoesNotExist:
                raise CommandError(f"Aplikasi tujuan '{tujuan_pkg}' tidak ditemukan.")
            try:
                hasil_list = [gabung_aplikasi(sumber, tujuan, dry_run=dry_run)]
            except ValueError as exc:
                raise CommandError(str(exc))
        else:
            hasil_list = gabung_semua_duplikat(dry_run=dry_run)

        if not hasil_list:
            self.stdout.write(self.style.SUCCESS("Tidak ditemukan aplikasi duplikat."))
            return

        label = "[DRY-RUN] " if dry_run else ""
        for h in hasil_list:
            self.stdout.write(
                self.style.SUCCESS(
                    f"{label}{h.nama_aplikasi}: {h.sumber_pkg} -> {h.tujuan_pkg} "
                    f"(ulasan dipindah={h.ulasan_dipindah}, duplikat review_id dihapus={h.ulasan_duplikat_dihapus}, "
                    f"cluster dipindah={h.cluster_dipindah})"
                )
            )
