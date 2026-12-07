"""
Membandingkan dua file anotasi independen: kappa Cohen untuk "ulasan punya kebutuhan", kesepakatan WHAT, dan
daftar selisih untuk adjudikator (Sprint 3 bagian F).

    python manage.py bandingkan_anotasi --a data/anotasi/anotator_a.csv --b data/anotasi/anotator_b.csv
"""
import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from extraction.services import evaluasi as ev


class Command(BaseCommand):
    help = 'Hitung kesepakatan antar-anotator dan tulis daftar selisih untuk adjudikasi.'

    def add_arguments(self, parser):
        parser.add_argument('--a', required=True)
        parser.add_argument('--b', required=True)
        parser.add_argument('--keluar', default=None, help='default data/anotasi/selisih_adjudikasi.csv')

    def handle(self, *args, **opts):
        try:
            hasil = ev.bandingkan_anotasi_data(opts['a'], opts['b'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc))

        keluar = Path(opts['keluar']) if opts['keluar'] else Path(settings.BASE_DIR) / 'data' / 'anotasi' / 'selisih_adjudikasi.csv'
        keluar.parent.mkdir(parents=True, exist_ok=True)
        with open(keluar, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['review_id', 'jenis_selisih', 'isi_ulasan', 'A_who', 'A_what', 'A_why', 'B_who', 'B_what',
                        'B_why', 'putusan_who', 'putusan_what', 'putusan_why', 'ada_kebutuhan'])
            fmt = lambda an, k: ' || '.join(o[k] for o in an.objek)  # noqa: E731
            for r, jenis, x, y in hasil.selisih:
                w.writerow([
                    ev.aman_csv(r), ev.aman_csv(jenis), ev.aman_csv(x.isi_ulasan or y.isi_ulasan),
                    ev.aman_csv(fmt(x, 'who')), ev.aman_csv(fmt(x, 'what')), ev.aman_csv(fmt(x, 'why')),
                    ev.aman_csv(fmt(y, 'who')), ev.aman_csv(fmt(y, 'what')), ev.aman_csv(fmt(y, 'why')),
                    '', '', '', '',
                ])
        self.stdout.write(f'Ulasan dianotasi keduanya: {hasil.bersama} (belum: A={hasil.belum_a}, B={hasil.belum_b})')
        self.stdout.write(f'Kappa Cohen (ada/tidak ada kebutuhan): {hasil.kappa}')
        if hasil.kedua_ada:
            self.stdout.write(
                f'Kesepakatan penuh WHAT (ulasan yang keduanya beri kebutuhan): '
                f'{hasil.sepakat_what}/{hasil.kedua_ada} = {hasil.sepakat_what / hasil.kedua_ada:.0%}'
            )
        self.stdout.write(self.style.SUCCESS(f'{len(hasil.selisih)} selisih untuk adjudikator ditulis ke {keluar}'))
