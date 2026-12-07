"""
Beri nama topik cluster dengan LLM (menggantikan nama heuristik berupa potongan kalimat).

    python manage.py namai_cluster --dry-run
    python manage.py namai_cluster
    python manage.py namai_cluster --ulangi --provider kampus

Hanya cluster Menunggu Validasi yang namanya belum diubah manual. Bawaan: yang masih bernama heuristik.
"""
from django.core.management.base import BaseCommand, CommandError

from extraction.services import nama_cluster
from extraction.services.llm import LLMError


class Command(BaseCommand):
    help = 'Beri nama topik cluster (Menunggu Validasi, bukan nama manual) dengan LLM.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=None)
        parser.add_argument('--batch', type=int, default=12, help='Cluster per permintaan LLM (default 12).')
        parser.add_argument('--provider', default=None, help="'gemini' (default) atau 'kampus'.")
        parser.add_argument('--ulangi', action='store_true', help='Namai ulang juga yang sudah bernama LLM.')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **opts):
        try:
            r = nama_cluster.namai_cluster(provider=opts['provider'], batas=opts['limit'], batch=opts['batch'],
                                           ulang=opts['ulangi'], dry_run=opts['dry_run'])
        except (LLMError, ValueError) as exc:
            raise CommandError(f'{type(exc).__name__}: {exc}')
        if opts['dry_run']:
            self.stdout.write(f'[dry-run] {r.diproses} cluster akan dinamai.')
            return
        self.stdout.write(f'diproses={r.diproses} diganti={r.diganti} gagal={r.gagal}'
                          + (' | BERHENTI: kuota LLM habis, jalankan lagi nanti' if r.berhenti_kuota else ''))
