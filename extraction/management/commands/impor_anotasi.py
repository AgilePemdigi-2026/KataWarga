"""
Ubah file anotasi anotator (format bebas: kolom Relevance/WHO/WHAT/WHY/..., delimiter ; atau ,) menjadi format
baku alat evaluasi (Sprint 3 bagian F). File tanpa kolom review_id dicocokkan ke file acuan lewat isi_ulasan.

    python manage.py impor_anotasi --file data/anotasi/mentah/m-pajak_baari.csv ^
        --acuan data/anotasi/mentah/id_go_pajak_djp_Sakha.csv --keluar data/anotasi/baari_mpajak.csv
"""
import csv
import re
from collections import defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from extraction.services import evaluasi as ev

KOLOM = ['review_id', 'aplikasi', 'package_name', 'skor_bintang', 'isi_ulasan', 'ada_kebutuhan',
         'who', 'what', 'why', 'catatan']


def _baca(path):
    teks = Path(path).read_text(encoding='utf-8-sig')
    try:
        dialek = csv.Sniffer().sniff(teks[:4096], delimiters=';,\t')
    except csv.Error:
        dialek = csv.excel
    baris = list(csv.DictReader(teks.splitlines(), dialect=dialek))
    return [{(k or '').strip().lower(): (v or '').strip() for k, v in r.items()} for r in baris]


def _kunci(t):
    return re.sub(r'\s+', ' ', (t or '').strip().lower())


class Command(BaseCommand):
    help = 'Ubah file anotasi (Relevance/WHO/WHAT/WHY) ke format baku evaluasi.'

    def add_arguments(self, parser):
        parser.add_argument('--file', required=True)
        parser.add_argument('--acuan', action='append', default=[],
                            help='CSV yang punya review_id + isi_ulasan (boleh berulang)')
        parser.add_argument('--keluar', required=True)

    def handle(self, *args, **opts):
        try:
            baris = _baca(opts['file'])
            acuan = [r for f in opts['acuan'] for r in _baca(f)]
        except OSError as exc:
            raise CommandError(str(exc))
        if not baris or 'isi_ulasan' not in baris[0]:
            raise CommandError("Kolom 'isi_ulasan' tidak ditemukan di --file.")
        antrean = defaultdict(list)  # ulasan kembar dipakai berurutan sesuai urutan file
        for r in acuan:
            if r.get('review_id'):
                antrean[_kunci(r['isi_ulasan'])].append(r)
        kolom_rel = next((k for k in ('relevance', 'relevansi', 'ada_kebutuhan') if k in baris[0]), None)
        if not kolom_rel:
            raise CommandError("Kolom 'Relevance' tidak ditemukan.")
        keluar, belum, tak_ketemu, kembar = [], 0, 0, 0
        for r in baris:
            rel = r.get(kolom_rel, '').lower()
            if rel not in ev._YA | ev._TIDAK:
                belum += 1
                continue
            meta = {}
            rid = r.get('review_id', '')
            if not rid:
                kand = antrean.get(_kunci(r['isi_ulasan']))
                if not kand:
                    tak_ketemu += 1
                    continue
                if len(kand) > 1:
                    kembar += 1
                meta = kand.pop(0)
                rid = meta['review_id']
            ada = rel in ev._YA
            what = r.get('what', '')
            if ada and not what:
                belum += 1
                continue
            keluar.append({
                'review_id': rid, 'aplikasi': meta.get('nama_aplikasi', r.get('nama_aplikasi', '')),
                'package_name': meta.get('package_name', r.get('package_name', '')),
                'skor_bintang': meta.get('skor_bintang', r.get('skor_bintang', '')),
                'isi_ulasan': r['isi_ulasan'], 'ada_kebutuhan': 'ya' if ada else 'tidak',
                'who': r.get('who', '') if ada else '', 'what': what if ada else '',
                'why': r.get('why', '') if ada else '', 'catatan': '',
            })
        out = Path(opts['keluar'])
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=KOLOM, delimiter=';')
            w.writeheader()
            w.writerows(keluar)
        self.stdout.write(f'{len(keluar)} ulasan ditulis ke {out} | belum berlabel/dilewati: {belum} | '
                         f'tak cocok ke acuan: {tak_ketemu} | teks kembar (dicocokkan urut): {kembar}')
