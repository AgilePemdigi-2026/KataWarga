"""
Ubah file anotasi anotator (format bebas: kolom Relevance/WHO/WHAT/WHY/..., delimiter ; atau ,) menjadi format
baku alat evaluasi (Sprint 3 bagian F). File tanpa kolom review_id dicocokkan ke file acuan lewat isi_ulasan.

    python manage.py impor_anotasi --file data/anotasi/mentah/m-pajak_baari.csv ^
        --acuan data/anotasi/mentah/id_go_pajak_djp_Sakha.csv --keluar data/anotasi/baari_mpajak.csv
"""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from extraction.services import evaluasi as ev

KOLOM = ev.KOLOM_ANOTASI


class Command(BaseCommand):
    help = 'Ubah file anotasi (Relevance/WHO/WHAT/WHY) ke format baku evaluasi.'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True)
        parser.add_argument('--acuan', action='append', default=[],
                            help='CSV yang punya review_id + isi_ulasan (boleh berulang)')
        parser.add_argument('--keluar', required=True)

    def handle(self, *args, **opts):
        try:
            ringkas = ev.impor_anotasi_csv(opts['file'], opts['acuan'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc))
        out = Path(opts['keluar'])
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=ev.KOLOM_ANOTASI, delimiter=';')
            w.writeheader()
            for row in ringkas.baris:
                w.writerow({k: ev.aman_csv(v) for k, v in row.items()})
        self.stdout.write(
            f'{len(ringkas.baris)} ulasan ditulis ke {out} | belum berlabel/dilewati: {ringkas.belum} | '
            f'tak cocok ke acuan: {ringkas.tak_ketemu} | teks kembar (dicocokkan urut): {ringkas.kembar}'
        )
