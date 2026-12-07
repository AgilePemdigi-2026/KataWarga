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
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

AMBANG_TOKEN = 0.5
AMBANG_COSINE = 0.7

KOLOM_ANOTASI = [
    'review_id', 'aplikasi', 'package_name', 'skor_bintang', 'isi_ulasan',
    'ada_kebutuhan', 'who', 'what', 'why', 'catatan',
]
BUCKET_BINTANG = (('rendah', (1, 2)), ('sedang', (3, 3)), ('tinggi', (4, 5)))

_RE_NON_KATA = re.compile(r'[^\w\s]', re.UNICODE)
_AWALAN_FORMULA_CSV = ('=', '+', '-', '@', '\t', '\r')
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


def aman_csv(nilai):
    """Netralkan prefiks formula Excel (=, +, -, @, tab, CR) pada ekspor CSV."""
    if nilai is None:
        return ''
    if isinstance(nilai, (int, float)):
        return nilai
    teks = str(nilai)
    if teks and teks[0] in _AWALAN_FORMULA_CSV:
        return "'" + teks
    return teks


def _lepas_prefiks_csv(teks):
    """Lepas satu tanda petik penetral bila sel berasal dari ekspor `aman_csv`."""
    if len(teks) >= 2 and teks[0] == "'" and teks[1] in _AWALAN_FORMULA_CSV:
        return teks[1:]
    return teks


def _buka_pembaca_csv(path):
    """Baca CSV UTF-8/BOM dengan deteksi delimiter dan dukungan field multibaris (StringIO)."""
    teks = Path(path).read_text(encoding='utf-8-sig')
    try:
        dialek = csv.Sniffer().sniff(teks[:4096], delimiters=';,\t')
    except csv.Error:
        dialek = csv.excel
    return csv.DictReader(io.StringIO(teks, newline=''), dialect=dialek)


def baca_csv_dict(path):
    """Baca CSV menjadi list[dict] dengan key huruf kecil; kolom ekstra (key None) diabaikan aman."""
    pembaca = _buka_pembaca_csv(path)
    hasil = []
    for baris in pembaca:
        hasil.append({
            k.strip().lower().lstrip('\ufeff'): _lepas_prefiks_csv((v or '').strip())
            for k, v in baris.items()
            if k is not None and isinstance(v, (str, type(None)))
        })
    return hasil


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

    def _skor_rinci(self, a, b):
        na, nb = normalisasi(a), normalisasi(b)
        if not na or not nb:
            return 0.0, None
        if na == nb:
            return 1.0, 1.0
        f1 = token_f1(na, nb)
        cos = None
        if self._vek.get(na) is not None and self._vek.get(nb) is not None:
            cos = cosine(self._vek[na], self._vek[nb])
        return f1, cos

    def skor(self, a, b):
        f1, cos = self._skor_rinci(a, b)
        if f1 < self.ambang_token and cos is not None and cos >= self.ambang_cosine:
            return max(f1, cos)
        return f1

    def cocok(self, a, b):
        f1, cos = self._skor_rinci(a, b)
        if f1 >= self.ambang_token:
            return True
        return self.embedder is not None and cos is not None and cos >= self.ambang_cosine


# --------------------------------------------------------------------------- anotasi & impor
@dataclass
class Anotasi:
    review_id: str
    isi_ulasan: str = ''
    aplikasi: str = ''
    objek: list = field(default_factory=list)  # list[{'who','what','why'}]; kosong = tanpa kebutuhan


@dataclass
class RingkasanImporAnotasi:
    baris: list = field(default_factory=list)
    belum: int = 0
    tak_ketemu: int = 0
    kembar: int = 0


@dataclass
class HasilBandingAnotasi:
    bersama: int
    belum_a: int
    belum_b: int
    kappa: float
    sepakat_what: int
    kedua_ada: int
    selisih: list  # list[(review_id, jenis_selisih, Anotasi A, Anotasi B)]


def _petakan_kolom(header):
    norm = {h.strip().lower().lstrip('\ufeff'): h for h in header if h is not None}
    return {baku: next((norm[a] for a in alias if a in norm), None) for baku, alias in _ALIAS.items()}


def muat_anotasi(path):
    """
    Baca CSV anotasi (delimiter ; , atau tab terdeteksi otomatis; mendukung teks multibaris).
    Format panjang: satu baris per kebutuhan; ulasan dengan beberapa kebutuhan memakai `review_id`
    yang sama pada beberapa baris. Ulasan TANPA kebutuhan: `ada_kebutuhan` = tidak. Baris `what`
    kosong tanpa penanda dianggap BELUM dianotasi dan dilewati.
    Mengembalikan (dict review_id -> Anotasi, jumlah_belum_dianotasi).
    """
    pembaca = _buka_pembaca_csv(path)
    kol = _petakan_kolom(pembaca.fieldnames or [])
    if not kol['review_id'] or not kol['what']:
        raise ValueError(f"{path}: kolom wajib 'review_id' dan 'what' tidak ditemukan "
                         f"(kolom ada: {pembaca.fieldnames}).")
    ambil = lambda r, k: _lepas_prefiks_csv((r.get(kol[k]) or '').strip()) if kol[k] else ''  # noqa: E731
    hasil, belum, tegas_tanpa = {}, set(), set()
    for r in pembaca:
        rid = ambil(r, 'review_id')
        if not rid:
            continue
        a = hasil.setdefault(rid, Anotasi(rid, ambil(r, 'isi_ulasan'), ambil(r, 'aplikasi')))
        tanda = ambil(r, 'ada_kebutuhan').lower()
        if tanda in _TIDAK:
            tegas_tanpa.add(rid)
            continue
        what = ambil(r, 'what')
        if what:
            a.objek.append({'who': ambil(r, 'who'), 'what': what, 'why': ambil(r, 'why')})
    final = {}
    for rid, a in hasil.items():
        if a.objek or rid in tegas_tanpa:
            final[rid] = a
        else:
            belum.add(rid)
    return final, len(belum)


def _kunci_ulasan(teks):
    return re.sub(r'\s+', ' ', (teks or '').strip().lower())


def muat_devset(path):
    p = Path(path)
    if not p.exists():
        return set()
    return {baris.split('\t', 1)[1] for baris in p.read_text(encoding='utf-8').splitlines() if '\t' in baris}


def ambil_sampel_ulasan(daftar, jumlah, rng, seimbang):
    if jumlah < 1:
        raise ValueError('Jumlah sampel per aplikasi harus minimal 1.')
    if len(daftar) <= jumlah:
        return list(daftar)
    if not seimbang:
        return rng.sample(daftar, jumlah)
    per = {n: [u for u in daftar if lo <= u.skor_bintang <= hi] for n, (lo, hi) in BUCKET_BINTANG}
    hasil, sisa = [], jumlah
    for i, (nama, _) in enumerate(BUCKET_BINTANG):
        kuota = min(len(per[nama]), -(-sisa // (len(BUCKET_BINTANG) - i)))  # bagi rata sisa; bucket kecil habis semua
        hasil += rng.sample(per[nama], kuota)
        sisa -= kuota
    if sisa > 0:  # bucket kecil: isi sisa dari ulasan yang belum terambil
        ambil = {u.pk for u in hasil}
        hasil += rng.sample([u for u in daftar if u.pk not in ambil], sisa)
    return hasil


def _nilai_kolom(baris, kandidat_nama):
    for nama in kandidat_nama:
        if baris.get(nama):
            return baris[nama]
    return ''


def impor_anotasi_csv(path_file, path_acuan_list=()):
    """
    Konversi CSV anotasi format bebas ke format baku evaluasi.
    - Menangani field multibaris, kolom berlebih, alias kolom acuan (`isi_ulasan`/`ulasan`, `aplikasi`/`nama_aplikasi`).
    - Memvalidasi `ada and not what` SEBELUM mengambil entri antrean acuan.
    - Mendukung baris lanjutan (multi-kebutuhan untuk ulasan yang sama) meski file tidak punya `review_id`.
    """
    baris = baca_csv_dict(path_file)
    acuan = [r for f in path_acuan_list for r in baca_csv_dict(f)]
    if not baris or not any(k in baris[0] for k in _ALIAS['isi_ulasan']):
        raise ValueError("Kolom 'isi_ulasan' tidak ditemukan di --file.")
    if acuan and not any(k in acuan[0] for k in _ALIAS['isi_ulasan']):
        raise ValueError("Kolom 'isi_ulasan' tidak ditemukan di --acuan.")

    kolom_rel = next((k for k in _ALIAS['ada_kebutuhan'] if k in baris[0]), None)
    if not kolom_rel:
        raise ValueError("Kolom 'Relevance' tidak ditemukan.")

    antrean = defaultdict(list)  # ulasan kembar dipakai berurutan sesuai urutan file
    for r in acuan:
        rid_acuan = _nilai_kolom(r, _ALIAS['review_id'])
        teks_acuan = _nilai_kolom(r, _ALIAS['isi_ulasan'])
        if rid_acuan and teks_acuan:
            antrean[_kunci_ulasan(teks_acuan)].append(r)

    ringkas = RingkasanImporAnotasi()
    terakhir = None  # (kunci_teks, review_id, meta) untuk baris multi-kebutuhan berurutan
    for r in baris:
        rel = r.get(kolom_rel, '').lower()
        if rel not in _YA | _TIDAK:
            ringkas.belum += 1
            continue
        ada = rel in _YA
        what = _nilai_kolom(r, _ALIAS['what'])
        if ada and not what:
            ringkas.belum += 1
            continue

        isi = _nilai_kolom(r, _ALIAS['isi_ulasan'])
        kunci = _kunci_ulasan(isi)
        meta = {}
        rid = _nilai_kolom(r, _ALIAS['review_id'])
        if not rid:
            kand = antrean.get(kunci)
            if kand:
                if len(kand) > 1:
                    ringkas.kembar += 1
                meta = kand.pop(0)
                rid = _nilai_kolom(meta, _ALIAS['review_id'])
            elif terakhir and terakhir[0] == kunci and ada:
                # Baris lanjutan untuk ulasan yang sama (multi-kebutuhan) saat file tanpa review_id
                _, rid, meta = terakhir
            else:
                ringkas.tak_ketemu += 1
                continue
        terakhir = (kunci, rid, meta)
        aplikasi = (
            _nilai_kolom(meta, ('aplikasi', 'nama_aplikasi'))
            or _nilai_kolom(r, ('aplikasi', 'nama_aplikasi'))
        )
        ringkas.baris.append({
            'review_id': rid,
            'aplikasi': aplikasi,
            'package_name': meta.get('package_name') or r.get('package_name', ''),
            'skor_bintang': meta.get('skor_bintang') or r.get('skor_bintang', ''),
            'isi_ulasan': isi,
            'ada_kebutuhan': 'ya' if ada else 'tidak',
            'who': _nilai_kolom(r, _ALIAS['who']) if ada else '',
            'what': what if ada else '',
            'why': _nilai_kolom(r, _ALIAS['why']) if ada else '',
            'catatan': '',
        })
    return ringkas


def _who_cocok(a, b, pencocok):
    if not a and not b:
        return True
    if bool(a) != bool(b):
        return False
    return who_baku(a) == who_baku(b) or pencocok.cocok(a, b)


def _why_cocok(a, b, pencocok):
    if not a and not b:
        return True
    if bool(a) != bool(b):
        return False
    return pencocok.cocok(a, b)


def bandingkan_anotasi_data(path_a, path_b, pencocok=None):
    """Hitung kappa Cohen, kesepakatan WHAT, dan daftar selisih (termasuk isi WHY & who_baku)."""
    a, belum_a = muat_anotasi(path_a)
    b, belum_b = muat_anotasi(path_b)
    bersama = sorted(set(a) & set(b))
    if not bersama:
        raise ValueError('Tidak ada review_id yang dianotasi oleh kedua anotator.')
    pencocok = pencocok or Pencocok()
    label_a = ['ada' if a[r].objek else 'tidak' for r in bersama]
    label_b = ['ada' if b[r].objek else 'tidak' for r in bersama]
    kappa = cohen_kappa(label_a, label_b)
    selisih, sepakat_what, kedua_ada = [], 0, 0
    for r in bersama:
        ga, gb = a[r].objek, b[r].objek
        if bool(ga) != bool(gb):
            jenis = 'kebutuhan_beda'
        else:
            pas = pasangkan(ga, gb, pencocok)
            if ga:
                kedua_ada += 1
                sepakat_what += len(pas) == len(ga) == len(gb)
            jenis = '' if len(pas) == len(ga) == len(gb) else 'what_beda'
            if not jenis:
                for i, j in pas:
                    if not _who_cocok(ga[i]['who'], gb[j]['who'], pencocok) or not _why_cocok(
                        ga[i]['why'], gb[j]['why'], pencocok
                    ):
                        jenis = 'who_why_beda'
                        break
        if jenis:
            selisih.append((r, jenis, a[r], b[r]))
    return HasilBandingAnotasi(
        bersama=len(bersama),
        belum_a=belum_a,
        belum_b=belum_b,
        kappa=kappa,
        sepakat_what=sepakat_what,
        kedua_ada=kedua_ada,
        selisih=selisih,
    )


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
    return 1.0 if abs(1.0 - pe) < 1e-12 else round((po - pe) / (1 - pe), 4)
