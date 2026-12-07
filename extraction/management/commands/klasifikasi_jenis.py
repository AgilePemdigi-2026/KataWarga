"""
Mengklasifikasikan hasil ekstraksi menjadi BUG (pelaporan bug), FITUR (request fitur), atau LAINNYA (pujian/permintaan umum) dengan LLM.

    python manage.py klasifikasi_jenis --dry-run
    python manage.py klasifikasi_jenis
    python manage.py klasifikasi_jenis --ulangi --provider kampus
"""
from django.core.management.base import BaseCommand, CommandError

from extraction.services import jenis
from extraction.services.llm import LLMError


class Command(BaseCommand):
    help = 'Beri label jenis kebutuhan (BUG/FITUR) pada hasil ekstraksi yang belum berlabel.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=None)
        parser.add_argument('--batch', type=int, default=30, help='Kebutuhan per permintaan LLM (default 30).')
        parser.add_argument('--app', action='append', default=[], metavar='PACKAGE')
        parser.add_argument('--provider', default=None, help="'gemini' (default) atau 'kampus'.")
        parser.add_argument('--ulangi', action='store_true', help='Klasifikasi ulang yang sudah berlabel.')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **opts):
        try:
            r = jenis.isi_jenis(provider=opts['provider'], batas=opts['limit'], batch=opts['batch'],
                                ulang=opts['ulangi'], dry_run=opts['dry_run'], aplikasi_pkg=opts['app'] or None)
        except (LLMError, ValueError) as exc:
            raise CommandError(f'{type(exc).__name__}: {exc}')
        if opts['dry_run']:
            self.stdout.write(f'[dry-run] {r.diproses} hasil ekstraksi akan diklasifikasi.')
            return
        self.stdout.write(f'diproses={r.diproses} bug={r.bug} fitur={r.fitur} lainnya={r.lainnya} gagal/kosong={r.gagal}'
                          + (' | BERHENTI: kuota LLM habis, jalankan lagi nanti' if r.berhenti_kuota else ''))
