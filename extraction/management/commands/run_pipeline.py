"""
Management command: python manage.py run_pipeline [--skip-scrape] [--app PKG] [--count N] [--extractor NAME] [--metode embedding|tfidf] [--dry-run]

Orkestrasi pipeline terjadwal/manual (Issue #23 / BL-05D, FR-EKS-01/09/10/11/12).
Cocok dipanggil dari cron atau Coolify Scheduled Task (mis. setiap hari pukul 02:00 WIB).
Keluar dengan kode != 0 bila ada kegagalan tahap/aplikasi agar scheduler dapat memberi peringatan.
"""
from django.core.management.base import BaseCommand, CommandError

from extraction.services.pipeline import jalankan_pipeline


class Command(BaseCommand):
    help = 'Jalankan orkestrasi pipeline utuh: scrape -> filter -> ekstrak -> cluster.'

    def add_arguments(self, parser):
        parser.add_argument('--skip-scrape', action='store_true',
                            help='Lewati scraping Play Store; proses ulasan tersimpan saja.')
        parser.add_argument('--app', action='append', default=[], metavar='PACKAGE',
                            help='Batasi pada package_name tertentu (boleh diulang).')
        parser.add_argument('--count', type=int, default=None,
                            help='Jumlah ulasan per aplikasi saat scraping.')
        parser.add_argument('--extractor', default=None,
                            help='Nama ekstraktor (aturan | gemini | kampus).')
        parser.add_argument('--metode', choices=['embedding', 'tfidf'], default=None,
                            help='Metode clustering (default: settings.CLUSTERING["metode"]).')
        parser.add_argument('--ganti-aturan', action='store_true',
                            help='Hapus hasil ekstraksi baseline aturan (0,60) beserta cluster/UserStory belum '
                                 'disetujui sebelum mengekstrak ulang memakai ekstraktor LLM.')
        parser.add_argument('--checkpoint-parsial', action='store_true',
                            help='Aktifkan mode checkpoint parsial saat scraping (default: atomic per-app).')
        parser.add_argument('--sumber', default='manual',
                            help='Penanda pemicu di log (mis. manual atau cron).')
        parser.add_argument('--dry-run', action='store_true',
                            help='Jalankan tanpa menulis perubahan ke basis data.')

    def handle(self, *args, **opts):
        if opts['count'] is not None and opts['count'] < 1:
            raise CommandError('--count harus minimal 1.')

        try:
            hasil = jalankan_pipeline(
                skip_scrape=opts['skip_scrape'],
                aplikasi_pkg=opts['app'] or None,
                jumlah_scrape=opts['count'],
                ekstraktor_nama=opts['extractor'],
                metode_cluster=opts['metode'],
                ganti_aturan=opts['ganti_aturan'],
                dry_run=opts['dry_run'],
                checkpoint_parsial=opts['checkpoint_parsial'],
                sumber=opts['sumber'],
            )
        except ValueError as exc:
            raise CommandError(str(exc))

        if opts['ganti_aturan']:
            self.stdout.write(
                f"Pembersihan aturan{' (dry-run)' if opts['dry_run'] else ''}: "
                f"hasil_dihapus={hasil.aturan_dihapus}, "
                f"cluster_dihapus={hasil.cluster_aturan_dihapus}, "
                f"story_dihapus={hasil.story_aturan_dihapus}"
            )

        ringkasan = (
            f"Pipeline [{opts['sumber']}] selesai: "
            f"scrape_baru={hasil.scraping_baru}, "
            f"ekstraksi_hasil={hasil.ekstraksi_hasil}/{hasil.ekstraksi_diproses}, "
            f"cluster_baru={hasil.cluster_baru}"
            + (' (dry-run)' if opts['dry_run'] else '')
        )
        self.stdout.write(self.style.SUCCESS(ringkasan))
        for p in hasil.peringatan:
            self.stderr.write(self.style.WARNING(f'Peringatan: {p}'))

        if hasil.ada_galat:
            detail = []
            if hasil.scraping_gagal:
                detail.append(f"scraping gagal: {', '.join(hasil.scraping_gagal)}")
            if hasil.ekstraksi_gagal:
                detail.append(f'ekstraksi gagal: {hasil.ekstraksi_gagal} ulasan')
            detail.extend(hasil.galat)
            raise CommandError('Pipeline selesai dengan galat — ' + '; '.join(detail))
