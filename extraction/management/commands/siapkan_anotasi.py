"""
Menyiapkan sampel ulasan untuk anotasi manual (Sprint 3 bagian F).

- Hanya ulasan LOLOS filter yang punya review_id.
- Ulasan himpunan pengembangan (data/devset_review_ids.txt) DIKECUALIKAN: prompt sudah disetel pada isinya.
- Acak dengan seed tetap agar sampel dapat direproduksi; `--strata-bintang seimbang` mengambil sedapat mungkin
  sama banyak dari bintang rendah (1-2), sedang (3), dan tinggi (4-5).

    python manage.py siapkan_anotasi --per-aplikasi 50 --seed 42
    python manage.py siapkan_anotasi --dry-run
"""
import csv
import random
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from reviews.models import Ulasan

KOLOM = ['review_id', 'aplikasi', 'package_name', 'skor_bintang', 'isi_ulasan', 'ada_kebutuhan', 'who', 'what', 'why',
         'catatan']
BUCKET = (('rendah', (1, 2)), ('sedang', (3, 3)), ('tinggi', (4, 5)))


def muat_devset(path):
    if not path.exists():
        return set()
    return {baris.split('\t', 1)[1] for baris in path.read_text(encoding='utf-8').splitlines() if '\t' in baris}


def ambil_sampel(daftar, jumlah, rng, seimbang):
    if len(daftar) <= jumlah:
        return list(daftar)
    if not seimbang:
        return rng.sample(daftar, jumlah)
    per = {n: [u for u in daftar if lo <= u.skor_bintang <= hi] for n, (lo, hi) in BUCKET}
    hasil, sisa = [], jumlah
    for i, (nama, _) in enumerate(BUCKET):
        kuota = min(len(per[nama]), -(-sisa // (len(BUCKET) - i)))  # bagi rata sisa; bucket kecil habis semua
        hasil += rng.sample(per[nama], kuota)
        sisa -= kuota
    if sisa > 0:  # bucket kecil: isi sisa dari ulasan yang belum terambil
        ambil = {u.pk for u in hasil}
        hasil += rng.sample([u for u in daftar if u.pk not in ambil], sisa)
    return hasil


class Command(BaseCommand):
    help = 'Buat CSV sampel ulasan (di luar himpunan pengembangan) untuk anotasi manual.'

    def add_arguments(self, parser):
        parser.add_argument('--per-aplikasi', type=int, default=50)
        parser.add_argument('--seed', type=int, default=42)
        parser.add_argument('--strata-bintang', choices=['acak', 'seimbang'], default='acak')
        parser.add_argument('--devset', default=None, help='default data/devset_review_ids.txt')
        parser.add_argument('--keluar', default=None, help='default data/anotasi/sampel_anotasi.csv')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **opts):
        dasar = Path(settings.BASE_DIR) / 'data'
        dev_path = Path(opts['devset']) if opts['devset'] else dasar / 'devset_review_ids.txt'
        if not dev_path.exists():
            self.stderr.write(self.style.WARNING(
                f'{dev_path} tidak ditemukan: tidak ada ulasan yang dikecualikan. Jalankan catat_devset dulu '
                'bila prompt sudah disetel pada data ini.'))
        dev = muat_devset(dev_path)
        rng = random.Random(opts['seed'])
        terpilih, ringkas = [], []
        pkgs = list(Ulasan.objects.values_list('aplikasi__package_name', flat=True).distinct().order_by(
            'aplikasi__package_name'))
        for pkg in pkgs:
            kand = list(Ulasan.objects.filter(
                aplikasi__package_name=pkg, status_filter=Ulasan.StatusFilter.LOLOS, review_id__isnull=False,
            ).exclude(review_id__in=dev).select_related('aplikasi').order_by('review_id'))
            kand = [u for u in kand if u.review_id]
            pilih = ambil_sampel(kand, opts['per_aplikasi'], rng, opts['strata_bintang'] == 'seimbang')
            if len(pilih) < opts['per_aplikasi']:
                self.stderr.write(self.style.WARNING(
                    f'{pkg}: hanya {len(pilih)} kandidat (diminta {opts["per_aplikasi"]}); tambah scraping.'))
            ringkas.append((pkg, len(kand), len(pilih)))
            terpilih += sorted(pilih, key=lambda u: u.review_id)
        for pkg, k, n in ringkas:
            self.stdout.write(f'{pkg}: kandidat={k} terpilih={n}')
        if not terpilih:
            raise CommandError('Tidak ada ulasan yang dapat dipilih.')
        if opts['dry_run']:
            return
        keluar = Path(opts['keluar']) if opts['keluar'] else dasar / 'anotasi' / 'sampel_anotasi.csv'
        keluar.parent.mkdir(parents=True, exist_ok=True)
        with open(keluar, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(KOLOM)
            for u in terpilih:
                w.writerow([u.review_id, u.aplikasi.nama_aplikasi, u.aplikasi.package_name, u.skor_bintang,
                            ' '.join(u.isi_ulasan.split()), '', '', '', '', ''])
        self.stdout.write(self.style.SUCCESS(f'{len(terpilih)} ulasan ditulis ke {keluar}'))
