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
            a, belum_a = ev.muat_anotasi(opts['a'])
            b, belum_b = ev.muat_anotasi(opts['b'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc))
        bersama = sorted(set(a) & set(b))
        if not bersama:
            raise CommandError('Tidak ada review_id yang dianotasi oleh kedua anotator.')
        pencocok = ev.Pencocok()
        label_a = ['ada' if a[r].objek else 'tidak' for r in bersama]
        label_b = ['ada' if b[r].objek else 'tidak' for r in bersama]
        kappa = ev.cohen_kappa(label_a, label_b)
        selisih, sepakat_what, kedua_ada = [], 0, 0
        for r in bersama:
            ga, gb = a[r].objek, b[r].objek
            if bool(ga) != bool(gb):
                jenis = 'kebutuhan_beda'
            else:
                pas = ev.pasangkan(ga, gb, pencocok)
                if ga:
                    kedua_ada += 1
                    sepakat_what += len(pas) == len(ga) == len(gb)
                jenis = '' if len(pas) == len(ga) == len(gb) else 'what_beda'
                if not jenis:
                    for i, j in pas:
                        if (not ga[i]['why']) != (not gb[j]['why']) or (
                                ga[i]['who'] and gb[j]['who'] and not pencocok.cocok(ga[i]['who'], gb[j]['who'])):
                            jenis = 'who_why_beda'
            if jenis:
                selisih.append((r, jenis, a[r], b[r]))
        keluar = Path(opts['keluar']) if opts['keluar'] else Path(settings.BASE_DIR) / 'data' / 'anotasi' / 'selisih_adjudikasi.csv'
        keluar.parent.mkdir(parents=True, exist_ok=True)
        with open(keluar, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['review_id', 'jenis_selisih', 'isi_ulasan', 'A_who', 'A_what', 'A_why', 'B_who', 'B_what',
                        'B_why', 'putusan_who', 'putusan_what', 'putusan_why', 'ada_kebutuhan'])
            fmt = lambda an, k: ' || '.join(o[k] for o in an.objek)  # noqa: E731
            for r, jenis, x, y in selisih:
                w.writerow([r, jenis, x.isi_ulasan or y.isi_ulasan, fmt(x, 'who'), fmt(x, 'what'), fmt(x, 'why'),
                            fmt(y, 'who'), fmt(y, 'what'), fmt(y, 'why'), '', '', '', ''])
        self.stdout.write(f'Ulasan dianotasi keduanya: {len(bersama)} (belum: A={belum_a}, B={belum_b})')
        self.stdout.write(f'Kappa Cohen (ada/tidak ada kebutuhan): {kappa}')
        if kedua_ada:
            self.stdout.write(f'Kesepakatan penuh WHAT (ulasan yang keduanya beri kebutuhan): '
                              f'{sepakat_what}/{kedua_ada} = {sepakat_what / kedua_ada:.0%}')
        self.stdout.write(self.style.SUCCESS(f'{len(selisih)} selisih untuk adjudikator ditulis ke {keluar}'))
