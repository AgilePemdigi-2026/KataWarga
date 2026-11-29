"""
Mengevaluasi ekstraktor terhadap anotasi manual (Sprint 3 bagian F). Tidak menulis ke basis data.

    # jalankan ekstraktor pada ulasan beranotasi lalu nilai (prediksi disimpan agar dapat dinilai ulang tanpa LLM)
    python manage.py evaluasi_ekstraksi --anotasi data/anotasi/gold.csv --ekstraktor gemini --ekstraktor aturan

    # nilai ulang dari prediksi tersimpan (tanpa memakai kuota LLM)
    python manage.py evaluasi_ekstraksi --anotasi data/anotasi/gold.csv --ekstraktor gemini --pakai-prediksi

    # kecocokan semantik (cosine >= 0,7) memakai embedding; MEMAKAI KUOTA embedding (teks unik saja)
    python manage.py evaluasi_ekstraksi --anotasi gold.csv --ekstraktor gemini --pakai-prediksi --semantik gemini
"""
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from extraction.services import evaluasi as ev
from extraction.services.registry import get_ekstraktor


def _aman(teks):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', teks).strip('_') or 'x'


class Command(BaseCommand):
    help = 'Hitung P/R/F1 WHO/WHAT/WHY dan deteksi kebutuhan terhadap anotasi manual.'

    def add_arguments(self, parser):
        parser.add_argument('--anotasi', required=True, help='CSV gold (hasil adjudikasi).')
        parser.add_argument('--ekstraktor', action='append', help='Boleh diulang. Default: gemini.')
        parser.add_argument('--semantik', choices=['tidak', 'gemini', 'kampus'], default='tidak')
        parser.add_argument('--pakai-prediksi', action='store_true',
                            help='Pakai prediksi tersimpan bila ada (tanpa memanggil ekstraktor).')
        parser.add_argument('--keluar', default=None, help='Folder hasil (default data/evaluasi/<waktu>).')
        parser.add_argument('--batas', type=int, default=None, help='Hanya N ulasan pertama (uji cepat).')

    def handle(self, *args, **opts):
        try:
            gold, belum = ev.muat_anotasi(opts['anotasi'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc))
        if opts['batas']:
            gold = dict(list(gold.items())[:opts['batas']])
        if not gold:
            raise CommandError('Tidak ada ulasan beranotasi. Isi kolom what (atau ada_kebutuhan=tidak).')
        if belum:
            self.stderr.write(self.style.WARNING(f'{belum} ulasan belum dianotasi dan dilewati.'))
        waktu = datetime.now().strftime('%Y%m%d_%H%M%S')
        dasar = Path(settings.BASE_DIR) / 'data' / 'evaluasi'
        keluar = Path(opts['keluar']) if opts['keluar'] else dasar / waktu
        keluar.mkdir(parents=True, exist_ok=True)
        cache_pred = dasar / 'prediksi'
        cache_pred.mkdir(parents=True, exist_ok=True)

        embedder = None
        if opts['semantik'] != 'tidak':
            from extraction.services.clustering_embedding import GeminiEmbedder
            embedder = GeminiEmbedder(provider=opts['semantik'])

        ids = list(gold)
        hasil_semua = []
        for nama in opts['ekstraktor'] or ['gemini']:
            try:
                ekstraktor = get_ekstraktor(nama)
            except Exception as exc:  # konfigurasi/kunci salah: tampilkan pesan jelas
                raise CommandError(f'Ekstraktor {nama}: {exc}')
            ident = f'{ekstraktor.nama}_{_aman(ekstraktor.model or "-")}_{_aman(ekstraktor.versi_prompt or "-")}'
            berkas = cache_pred / f'pred_{ident}.json'
            galat = 0
            if opts['pakai_prediksi'] and berkas.exists():
                tersimpan = json.loads(berkas.read_text(encoding='utf-8'))['prediksi']
                pred = {rid: tersimpan.get(rid) for rid in ids}
                kurang = [rid for rid, v in pred.items() if v is None]
                if kurang:
                    raise CommandError(f'{berkas.name} tidak memuat {len(kurang)} ulasan gold; jalankan tanpa '
                                       '--pakai-prediksi.')
                self.stdout.write(f'[{ident}] memakai prediksi tersimpan ({berkas.name})')
            else:
                self.stdout.write(f'[{ident}] menjalankan ekstraktor pada {len(ids)} ulasan...')
                keluaran = ekstraktor.ekstrak_batch([gold[rid].isi_ulasan for rid in ids])
                pred = {}
                for rid, k in zip(ids, keluaran):
                    if isinstance(k, Exception):
                        galat += 1
                        pred[rid] = []
                        self.stderr.write(f'  galat {rid}: {type(k).__name__}: {k}')
                    else:
                        pred[rid] = [{'who': h.who or '', 'what': h.what or '', 'why': h.why or ''} for h in k]
                berkas.write_text(json.dumps({
                    'ekstraktor': ekstraktor.nama, 'model': ekstraktor.model, 'versi_prompt': ekstraktor.versi_prompt,
                    'dibuat': waktu, 'prediksi': pred}, ensure_ascii=False, indent=1), encoding='utf-8')
            pencocok = ev.Pencocok(embedder)
            if embedder:
                teks = [o[k] for rid in ids for o in gold[rid].objek + pred[rid] for k in ('who', 'what', 'why')]
                n = pencocok.siapkan(teks)
                self.stdout.write(f'  embedding: {n} teks unik')
            total, per_app = Counter(), defaultdict(Counter)
            for rid in ids:
                c = ev.nilai_ulasan(gold[rid].objek, pred[rid], pencocok)
                total += c
                per_app[gold[rid].aplikasi or '-'] += c
            hasil_semua.append({
                'ekstraktor': ekstraktor.nama, 'model': ekstraktor.model, 'versi_prompt': ekstraktor.versi_prompt,
                'semantik': opts['semantik'], 'galat_ulasan': galat,
                'keseluruhan': ev.ringkas(total), 'per_aplikasi': {a: ev.ringkas(c) for a, c in sorted(per_app.items())},
            })
        self._tulis(hasil_semua, keluar, len(ids), opts)

    def _tulis(self, hasil, keluar, n, opts):
        baris = ['| Ekstraktor | Model | Prompt | Ulasan | WHO P/R/F1 | WHAT P/R/F1 | WHY P/R/F1 | Deteksi F1 | WHY dikarang |',
                 '|---|---|---|---|---|---|---|---|---|']
        f3 = lambda m: f"{m['precision']:.2f}/{m['recall']:.2f}/{m['f1']:.2f}"  # noqa: E731
        for h in hasil:
            k = h['keseluruhan']
            hal = k['why_gold_kosong']['tingkat_halusinasi']
            baris.append(f"| {h['ekstraktor']} | {h['model'] or '-'} | {h['versi_prompt'] or '-'} | {n} | {f3(k['who'])} | "
                         f"{f3(k['what'])} | {f3(k['why'])} | {k['deteksi_kebutuhan']['f1']:.2f} | "
                         f"{'-' if hal is None else format(hal, '.0%')} |")
        md = '\n'.join(baris)
        (keluar / 'ringkasan.json').write_text(json.dumps(
            {'anotasi': opts['anotasi'], 'jumlah_ulasan': n, 'ambang_token': ev.AMBANG_TOKEN,
             'ambang_cosine': ev.AMBANG_COSINE, 'hasil': hasil}, ensure_ascii=False, indent=1), encoding='utf-8')
        (keluar / 'ringkasan.md').write_text(md + '\n', encoding='utf-8')
        self.stdout.write('\n' + md + '\n')
        self.stdout.write(self.style.SUCCESS(f'Hasil disimpan di {keluar}'))
