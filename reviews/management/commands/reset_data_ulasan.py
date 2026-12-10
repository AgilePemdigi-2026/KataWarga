"""
Management command aman untuk mereset seluruh data ulasan & hasil pipeline
(Ulasan, HasilEkstraksi, GalatEkstraksi, Cluster, UserStory, BacklogItem, LogValidasi,
RiwayatScraping, NotifikasiPipeline, JobPipeline) sambil MEMPERTAHANKAN akun User dan
daftar Aplikasi.

Contoh:
    python manage.py reset_data_ulasan --dry-run
    python manage.py reset_data_ulasan --konfirmasi
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from backlog.models import BacklogItem
from extraction.models import (
    Cluster, ClusterAnggota, GalatEkstraksi, HasilEkstraksi, JobPipeline, LogValidasi, NotifikasiPipeline,
)
from reviews.models import Aplikasi, RiwayatScraping, Ulasan
from stories.models import UserStory


class Command(BaseCommand):
    help = 'Reset bersih data ulasan s.d. backlog tanpa menghapus akun User maupun daftar Aplikasi.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--konfirmasi',
            action='store_true',
            help='Wajib disertakan untuk benar-benar menghapus seluruh data ulasan & hasil pipeline.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Tampilkan jumlah objek yang akan dihapus tanpa mengubah basis data.',
        )

    def handle(self, *args, **opts):
        dry_run = opts['dry_run']
        konfirmasi = opts['konfirmasi']
        if not dry_run and not konfirmasi:
            raise CommandError(
                'Operasi destruktif: jalankan dengan --dry-run untuk pratinjau, '
                'atau sertakan --konfirmasi untuk benar-benar mereset data ulasan.'
            )

        hitungan = {
            'BacklogItem': BacklogItem.objects.count(),
            'UserStory': UserStory.objects.count(),
            'ClusterAnggota': ClusterAnggota.objects.count(),
            'Cluster': Cluster.objects.count(),
            'HasilEkstraksi': HasilEkstraksi.objects.count(),
            'GalatEkstraksi': GalatEkstraksi.objects.count(),
            'LogValidasi': LogValidasi.objects.count(),
            'Ulasan': Ulasan.objects.count(),
            'RiwayatScraping': RiwayatScraping.objects.count(),
            'NotifikasiPipeline': NotifikasiPipeline.objects.count(),
            'JobPipeline': JobPipeline.objects.count(),
        }
        ringkas = ', '.join(f'{k}={v}' for k, v in hitungan.items())
        user_n = User.objects.count()
        app_n = Aplikasi.objects.count()

        if dry_run:
            self.stdout.write(f'[dry-run] Akan dihapus: {ringkas}')
            self.stdout.write(f'[dry-run] Dipertahankan: User={user_n}, Aplikasi={app_n}')
            return

        with transaction.atomic():
            BacklogItem.objects.all().delete()
            UserStory.objects.all().delete()
            ClusterAnggota.objects.all().delete()
            Cluster.objects.all().delete()
            HasilEkstraksi.objects.all().delete()
            GalatEkstraksi.objects.all().delete()
            LogValidasi.objects.all().delete()
            Ulasan.objects.all().delete()
            RiwayatScraping.objects.all().delete()
            NotifikasiPipeline.objects.all().delete()
            JobPipeline.objects.all().delete()

        self.stdout.write(self.style.SUCCESS(
            f'Reset selesai. Dihapus: {ringkas}. Dipertahankan: User={user_n}, Aplikasi={app_n}.'
        ))
