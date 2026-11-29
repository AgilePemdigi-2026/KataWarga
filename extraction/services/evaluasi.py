"""
Evaluasi ekstraksi user story terhadap anotasi manual (Sprint 3 bagian F).

Metode (mengikuti artikel acuan Prasetya et al., JISEBI 2026, dengan penyesuaian tertulis di bawah):
- Satu ulasan bisa punya beberapa kebutuhan. Objek prediksi dan objek gold dipasangkan satu-satu per ulasan
  berdasarkan kemiripan WHAT (serakah dari skor tertinggi). WHAT dianggap cocok bila ada kecocokan token
  (F1 token >= AMBANG_TOKEN) ATAU, bila embedding tersedia, cosine >= AMBANG_COSINE (0,7 pada artikel).
- WHO dan WHY dinilai pada pasangan yang WHAT-nya cocok dengan aturan kecocokan yang sama.
- Presisi = TP / jumlah nilai prediksi tak kosong; Recall = TP / jumlah nilai gold tak kosong (micro-average).
  Objek prediksi yang tidak berpasangan menjadi FP, objek gold yang tidak berpasangan menjadi FN.
- WHY boleh kosong pada gold (tidak tersurat). Dilaporkan terpisah: `why_kosong_benar` (gold kosong, prediksi
  kosong) dan `why_halusinasi` (gold kosong tetapi model mengisi), karena mengarang WHY adalah kegagalan utama.
- Deteksi kebutuhan per ulasan (ada/tidak ada) dilaporkan sebagai P/R/F1 tersendiri, serta kappa antar-anotator.
Modul ini fungsi murni (tanpa basis data) agar mudah diuji dan diulang.
"""
import csv
import re
from collections import Counter
from dataclasses import dataclass, field

AMBANG_TOKEN = 0.5
AMBANG_COSINE = 0.7

_RE_NON_KATA = re.compile(r'[^\w\s]', re.UNICODE)
_YA = {'ya', 'y', 'ada', '1', 'true', 'yes'}
_TIDAK = {'tidak', 't', 'n', 'no', '0', 'false', 'tidak ada'}
_ALIAS = {
    'review_id': ('review_id', 'id_ulasan', 'id'),
    'isi_ulasan': ('isi_ulasan', 'ulasan', 'review', 'teks'),
    'aplikasi': ('aplikasi', 'nama_aplikasi', 'package_name', 'app'),
    'who': ('who', 'siapa'),
    'what': ('what', 'apa'),
    'why': ('why', 'mengapa', 'kenapa'),
    'ada_kebutuhan': ('ada_kebutuhan', 'ada kebutuhan', 'kebutuhan', 'relevance', 'relevansi'),
}


def who_baku(teks):
    """Samakan penulisan WHO: 'User', 'user', 'pengguna SatuSehat', 'Pengguna IKD' -> 'pengguna'."""
    n = normalisasi(teks)
    if n.split()[:1] in (['user'], ['pengguna']):
        return 'pengguna'
    return n


def normalisasi(teks):
    return ' '.join(_RE_NON_KATA.sub(' ', (teks or '').lower()).split())


def token_f1(a, b):
    ta, tb = Counter(normalisasi(a).split()), Counter(normalisasi(b).split())
    if not ta or not tb:
        return 0.0
    irisan = sum((ta & tb).values())
    if not irisan:
        return 0.0
    p, r = irisan / sum(tb.values()), irisan / sum(ta.values())
    return 2 * p * r / (p + r)


def cosine(u, v):
    num = sum(x * y for x, y in zip(u, v))
    den = (sum(x * x for x in u) ** 0.5) * (sum(y * y for y in v) ** 0.5)
    return num / den if den else 0.0


class Pencocok:
    """Kecocokan dua teks. `embedder` (opsional) harus punya `.embed(list[str]) -> list[vektor]`."""

    def __init__(self, embedder=None, ambang_token=AMBANG_TOKEN, ambang_cosine=AMBANG_COSINE):
        self.embedder, self.ambang_token, self.ambang_cosine = embedder, ambang_token, ambang_cosine
        self._vek = {}

    def siapkan(self, teks_list):
        """Hitung embedding untuk teks unik (sekali saja). Tanpa embedder tidak melakukan apa pun."""
        if not self.embedder:
            return 0
        baru = sorted({normalisasi(t) for t in teks_list if normalisasi(t)} - set(self._vek))
        if baru:
            for k, v in zip(baru, self.embedder.embed(baru)):
                self._vek[k] = list(v)
        return len(baru)

    def skor(self, a, b):
        na, nb = normalisasi(a), normalisasi(b)
        if not na or not nb:
            return 0.0
        if na == nb:
            return 1.0
        s = token_f1(na, nb)
        if s < self.ambang_token and self._vek.get(na) is not None and self._vek.get(nb) is not None:
            c = cosine(self._vek[na], self._vek[nb])
            if c >= self.ambang_cosine:
                s = max(s, c)
        return s

    def cocok(self, a, b):
        s = self.skor(a, b)
        return s >= self.ambang_token or (self.embedder is not None and s >= self.ambang_cosine)


# --------------------------------------------------------------------------- anotasi
@dataclass
class Anotasi:
    review_id: str
    isi_ulasan: str = ''
    aplikasi: str = ''
    objek: list = field(default_factory=list)  # list[{'who','what','why'}]; kosong = tanpa kebutuhan


def _petakan_kolom(header):
    norm = {h.strip().lower().lstrip('﻿'): h for h in header}
    return {baku: next((norm[a] for a in alias if a in norm), None) for baku, alias in _ALIAS.items()}


def muat_anotasi(path):
    """
    Baca CSV anotasi (delimiter ; , atau tab terdeteksi otomatis). Format panjang: satu baris per kebutuhan;
    ulasan dengan beberapa kebutuhan memakai `review_id` yang sama pada beberapa baris. Ulasan TANPA kebutuhan:
    baris dengan `what` kosong dan `ada_kebutuhan` = tidak. Baris `what` kosong tanpa penanda dianggap BELUM
    dianotasi dan dilewati. Mengembalikan (dict review_id -> Anotasi, jumlah_belum_dianotasi).
    """
    with open(path, encoding='utf-8-sig', newline='') as f:
        teks = f.read()
    try:
        dialek = csv.Sniffer().sniff(teks[:4096], delimiters=';,\t')
    except csv.Error:
        dialek = csv.excel
    pembaca = csv.DictReader(teks.splitlines(), dialect=dialek)
    kol = _petakan_kolom(pembaca.fieldnames or [])
    if not kol['review_id'] or not kol['what']:
        raise ValueError(f"{path}: kolom wajib 'review_id' dan 'what' tidak ditemukan "
                         f"(kolom ada: {pembaca.fieldnames}).")
    ambil = lambda r, k: (r.get(kol[k]) or '').strip() if kol[k] else ''  # noqa: E731
    hasil, belum, tegas_tanpa = {}, set(), set()
    for r in pembaca:
        rid = ambil(r, 'review_id')
        if not rid:
            continue
        a = hasil.setdefault(rid, Anotasi(rid, ambil(r, 'isi_ulasan'), ambil(r, 'aplikasi')))
        what = ambil(r, 'what')
        if what:
            a.objek.append({'who': ambil(r, 'who'), 'what': what, 'why': ambil(r, 'why')})
        elif ambil(r, 'ada_kebutuhan').lower() in _TIDAK:
            tegas_tanpa.add(rid)
    final = {}
    for rid, a in hasil.items():
        if a.objek or rid in tegas_tanpa:
            final[rid] = a
        else:
            belum.add(rid)
    return final, len(belum)


# --------------------------------------------------------------------------- penilaian
def pasangkan(gold, pred, pencocok):
    """Pasangkan objek gold dan prediksi satu-satu menurut kemiripan WHAT. Kembalikan list[(i_gold, i_pred)]."""
    kandidat = []
    for i, g in enumerate(gold):
        for j, p in enumerate(pred):
            if pencocok.cocok(g['what'], p['what']):
                kandidat.append((pencocok.skor(g['what'], p['what']), i, j))
    kandidat.sort(key=lambda x: (-x[0], x[1], x[2]))
    pakai_g, pakai_p, hasil = set(), set(), []
    for _, i, j in kandidat:
        if i not in pakai_g and j not in pakai_p:
            pakai_g.add(i)
            pakai_p.add(j)
            hasil.append((i, j))
    return hasil


def nilai_ulasan(gold, pred, pencocok):
    """Hitungan mentah (Counter) untuk satu ulasan; dijumlahkan lintas ulasan untuk micro-average."""
    c = Counter()
    pas = pasangkan(gold, pred, pencocok)
    c['n_gold_what'] += len(gold)
    c['n_pred_what'] += len(pred)
    c['tp_what'] += len(pas)
    c['n_gold_who'] += sum(1 for g in gold if g['who'])
    c['n_pred_who'] += sum(1 for p in pred if p['who'])
    c['n_gold_why'] += sum(1 for g in gold if g['why'])
    c['n_pred_why'] += sum(1 for p in pred if p['why'])
    for i, j in pas:
        g, p = gold[i], pred[j]
        if g['who'] and p['who'] and (who_baku(g['who']) == who_baku(p['who']) or pencocok.cocok(g['who'], p['who'])):
            c['tp_who'] += 1
        if g['why'] and p['why'] and pencocok.cocok(g['why'], p['why']):
            c['tp_why'] += 1
        if not g['why']:
            c['pasangan_why_gold_kosong'] += 1
            c['why_kosong_benar' if not p['why'] else 'why_halusinasi'] += 1
    ada_g, ada_p = bool(gold), bool(pred)
    c['ulasan'] += 1
    c['kebutuhan_tp'] += ada_g and ada_p
    c['kebutuhan_fp'] += (not ada_g) and ada_p
    c['kebutuhan_fn'] += ada_g and not ada_p
    return c


def _prf(tp, n_pred, n_gold):
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return {'precision': round(p, 4), 'recall': round(r, 4),
            'f1': round(2 * p * r / (p + r), 4) if p + r else 0.0, 'tp': tp, 'n_pred': n_pred, 'n_gold': n_gold}


def ringkas(c):
    """Ubah Counter mentah menjadi metrik: P/R/F1 per WHO/WHAT/WHY, deteksi kebutuhan, dan statistik WHY kosong."""
    tp, fp, fn = c['kebutuhan_tp'], c['kebutuhan_fp'], c['kebutuhan_fn']
    kebutuhan = _prf(tp, tp + fp, tp + fn)
    kebutuhan.pop('n_pred'), kebutuhan.pop('n_gold')
    kosong = c['pasangan_why_gold_kosong']
    return {
        'ulasan': c['ulasan'],
        'who': _prf(c['tp_who'], c['n_pred_who'], c['n_gold_who']),
        'what': _prf(c['tp_what'], c['n_pred_what'], c['n_gold_what']),
        'why': _prf(c['tp_why'], c['n_pred_why'], c['n_gold_why']),
        'deteksi_kebutuhan': kebutuhan,
        'why_gold_kosong': {'pasangan': kosong, 'kosong_benar': c['why_kosong_benar'],
                            'halusinasi': c['why_halusinasi'],
                            'tingkat_halusinasi': round(c['why_halusinasi'] / kosong, 4) if kosong else None},
    }


def cohen_kappa(a, b):
    """Kappa Cohen untuk dua daftar label (sejajar)."""
    n = len(a)
    if n == 0 or n != len(b):
        raise ValueError('Daftar label kosong atau panjangnya berbeda.')
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 4)
