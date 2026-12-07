"""Uji bagian F: penilaian P/R/F1, pemuat anotasi, penyiap sampel, dan perintah evaluasi (tanpa jaringan)."""
import csv
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from extraction.services import evaluasi as ev
from extraction.services.base import Ekstraktor, HasilEkstrak
from reviews.models import Aplikasi, Ulasan


def obj(who='', what='', why=''):
    return {'who': who, 'what': what, 'why': why}


# --------------------------------------------------------------------------- fungsi murni
def test_token_f1_dan_normalisasi():
    assert ev.normalisasi('  Login,  ke APLIKASI!! ') == 'login ke aplikasi'
    assert ev.token_f1('login ke aplikasi', 'Login ke aplikasi.') == 1.0
    assert ev.token_f1('login aplikasi', 'unduh sertifikat') == 0.0
    assert 0 < ev.token_f1('login ke aplikasi', 'login dengan lancar ke aplikasi') < 1


def test_sempurna_dan_kosong():
    g = [obj('warga', 'login ke aplikasi', 'bisa mengakses layanan')]
    m = ev.ringkas(ev.nilai_ulasan(g, g, ev.Pencocok()))
    assert (m['what']['f1'], m['who']['f1'], m['why']['f1'], m['deteksi_kebutuhan']['f1']) == (1.0, 1.0, 1.0, 1.0)
    m = ev.ringkas(ev.nilai_ulasan(g, [], ev.Pencocok()))
    assert m['what']['recall'] == 0.0 and m['deteksi_kebutuhan']['recall'] == 0.0


def test_prediksi_berlebih_menurunkan_presisi_bukan_recall():
    g = [obj('warga', 'login ke aplikasi')]
    p = [obj('warga', 'login ke aplikasi'), obj('warga', 'mengunduh sertifikat vaksin')]
    m = ev.ringkas(ev.nilai_ulasan(g, p, ev.Pencocok()))
    assert (m['what']['precision'], m['what']['recall']) == (0.5, 1.0)


def test_pasangan_satu_satu_tidak_ganda():
    g = [obj(what='login ke aplikasi'), obj(what='login ke aplikasi lagi')]
    p = [obj(what='login ke aplikasi')]
    assert len(ev.pasangkan(g, p, ev.Pencocok())) == 1


def test_why_dikarang_dilaporkan():
    g = [obj('warga', 'login ke aplikasi', '')]
    p = [obj('warga', 'login ke aplikasi', 'agar lebih cepat')]
    m = ev.ringkas(ev.nilai_ulasan(g, p, ev.Pencocok()))
    assert m['why_gold_kosong'] == {'pasangan': 1, 'kosong_benar': 0, 'halusinasi': 1, 'tingkat_halusinasi': 1.0}
    assert m['why']['n_gold'] == 0 and m['why']['tp'] == 0
    p2 = [obj('warga', 'login ke aplikasi', '')]
    assert ev.ringkas(ev.nilai_ulasan(g, p2, ev.Pencocok()))['why_gold_kosong']['kosong_benar'] == 1


def test_ulasan_tanpa_kebutuhan():
    m = ev.ringkas(ev.nilai_ulasan([], [obj(what='apa saja')], ev.Pencocok()))
    assert m['deteksi_kebutuhan']['precision'] == 0.0 and m['what']['n_pred'] == 1
    m = ev.ringkas(ev.nilai_ulasan([], [], ev.Pencocok()))
    assert m['what']['n_pred'] == 0 and m['deteksi_kebutuhan']['f1'] == 0.0


class _EmbPalsu:
    VEK = {'masuk ke aplikasi': [1, 0], 'login ke aplikasi': [0.9, 0.1], 'unduh sertifikat': [0, 1]}

    def embed(self, teks):
        return [self.VEK[t] for t in teks]


def test_cosine_menyelamatkan_parafrasa_tanpa_kata_sama():
    # 'masuk ke aplikasi' vs 'login ke aplikasi': token F1 = 2/3 >= 0,5 -> cocok secara leksikal; pakai pasangan
    # yang tidak berbagi kata agar hanya cosine yang dapat menyelamatkan.
    _EmbPalsu.VEK['mengakses akun'] = [0.95, 0.05]
    _EmbPalsu.VEK['masuk ke sistem'] = [1, 0]
    assert not ev.Pencocok().cocok('mengakses akun', 'masuk ke sistem')
    assert ev.Pencocok(_EmbPalsu()).siapkan(['mengakses akun', 'masuk ke sistem']) == 2
    sem = ev.Pencocok(_EmbPalsu())
    sem.siapkan(['mengakses akun', 'masuk ke sistem'])
    assert sem.cocok('mengakses akun', 'masuk ke sistem')
    p = ev.Pencocok(_EmbPalsu())
    assert p.siapkan(['masuk ke aplikasi', 'login ke aplikasi', 'unduh sertifikat', 'login ke aplikasi']) == 3
    assert p.cocok('masuk ke aplikasi', 'login ke aplikasi')
    assert not p.cocok('masuk ke aplikasi', 'unduh sertifikat')


def test_kappa():
    assert ev.cohen_kappa(['a', 'a', 'b', 'b'], ['a', 'a', 'b', 'b']) == 1.0
    assert ev.cohen_kappa(['a', 'a', 'b', 'b'], ['a', 'b', 'a', 'b']) == 0.0
    with pytest.raises(ValueError):
        ev.cohen_kappa([], [])


# --------------------------------------------------------------------------- pemuat anotasi
def _tulis(path, baris, delim=';', header=('review_id', 'aplikasi', 'isi_ulasan', 'ada_kebutuhan', 'who', 'what', 'why')):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, delimiter=delim)
        w.writerow(header)
        w.writerows(baris)


def test_muat_anotasi_multi_objek_tanpa_kebutuhan_dan_belum(tmp_path):
    f = tmp_path / 'g.csv'
    _tulis(f, [
        ['r1', 'IKD', 'login gagal dan lambat', '', 'warga', 'login ke aplikasi', ''],
        ['r1', 'IKD', 'login gagal dan lambat', '', 'warga', 'aplikasi tidak lambat', 'hemat waktu'],
        ['r2', 'IKD', 'bagus', 'tidak', '', '', ''],
        ['r3', 'IKD', 'belum diisi', '', '', '', ''],
    ])
    gold, belum = ev.muat_anotasi(f)
    assert set(gold) == {'r1', 'r2'} and belum == 1
    assert len(gold['r1'].objek) == 2 and gold['r2'].objek == []


def test_muat_anotasi_delimiter_koma_dan_alias(tmp_path):
    f = tmp_path / 'g.csv'
    _tulis(f, [['r1', 'IKD', 'x', 'ya', 'warga', 'login', '']], delim=',', header=('id', 'app', 'ulasan', 'ada_kebutuhan', 'siapa', 'apa', 'mengapa'))
    gold, _ = ev.muat_anotasi(f)
    assert gold['r1'].objek == [{'who': 'warga', 'what': 'login', 'why': ''}]


def test_muat_anotasi_kolom_wajib_hilang(tmp_path):
    f = tmp_path / 'g.csv'
    _tulis(f, [['a', 'b']], header=('kolom1', 'kolom2'))
    with pytest.raises(ValueError):
        ev.muat_anotasi(f)


# --------------------------------------------------------------------------- perintah
class EkstraktorUji(Ekstraktor):
    nama, model, versi_prompt = 'uji', 'm-uji', 'v-uji'

    def ekstrak(self, teks):
        if 'galat' in teks:
            raise RuntimeError('rusak')
        return [HasilEkstrak(what='login ke aplikasi', who='warga')] if 'login' in teks else []


def test_perintah_evaluasi_dan_prediksi_tersimpan(tmp_path, settings, monkeypatch):
    settings.BASE_DIR = tmp_path
    f = tmp_path / 'gold.csv'
    _tulis(f, [['r1', 'IKD', 'tidak bisa login', 'ya', 'warga', 'login ke aplikasi', ''],
               ['r2', 'IKD', 'bagus sekali', 'tidak', '', '', ''],
               ['r3', 'IKD', 'galat di sini', 'ya', 'warga', 'sesuatu', '']])
    out = StringIO()
    keluar = tmp_path / 'hasil'
    call_command('evaluasi_ekstraksi', anotasi=str(f), ekstraktor=['extraction.tests.test_evaluasi.EkstraktorUji'],
                 keluar=str(keluar), stdout=out, stderr=StringIO())
    ringkas = json.loads((keluar / 'ringkasan.json').read_text(encoding='utf-8'))
    h = ringkas['hasil'][0]
    assert h['galat_ulasan'] == 1 and h['keseluruhan']['what']['tp'] == 1
    assert h['keseluruhan']['what']['n_gold'] == 2 and h['keseluruhan']['what']['n_pred'] == 1
    assert (keluar / 'ringkasan.md').exists()
    # nilai ulang dari prediksi tersimpan: ekstraktor tidak boleh dipanggil lagi
    def _dilarang(self, teks):
        raise AssertionError('tidak boleh dipanggil')
    monkeypatch.setattr(EkstraktorUji, 'ekstrak', _dilarang)
    call_command('evaluasi_ekstraksi', anotasi=str(f), ekstraktor=['extraction.tests.test_evaluasi.EkstraktorUji'],
                 keluar=str(tmp_path / 'hasil2'), pakai_prediksi=True, stdout=StringIO(), stderr=StringIO())
    h2 = json.loads((tmp_path / 'hasil2' / 'ringkasan.json').read_text(encoding='utf-8'))['hasil'][0]
    assert h2['keseluruhan']['what'] == h['keseluruhan']['what']


def test_perintah_evaluasi_tanpa_anotasi_terisi(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    f = tmp_path / 'gold.csv'
    _tulis(f, [['r1', 'IKD', 'x', '', '', '', '']])
    with pytest.raises(CommandError):
        call_command('evaluasi_ekstraksi', anotasi=str(f), stdout=StringIO(), stderr=StringIO())


def test_bandingkan_anotasi(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    a, b = tmp_path / 'a.csv', tmp_path / 'b.csv'
    _tulis(a, [['r1', 'IKD', 'u1', 'ya', 'warga', 'login ke aplikasi', ''], ['r2', 'IKD', 'u2', 'tidak', '', '', ''],
               ['r3', 'IKD', 'u3', 'ya', 'warga', 'unduh sertifikat', '']])
    _tulis(b, [['r1', 'IKD', 'u1', 'ya', 'warga', 'login ke aplikasi', ''], ['r2', 'IKD', 'u2', 'ya', 'warga', 'hal lain', ''],
               ['r3', 'IKD', 'u3', 'ya', 'warga', 'ganti password', '']])
    out = StringIO()
    keluar = tmp_path / 'selisih.csv'
    call_command('bandingkan_anotasi', a=str(a), b=str(b), keluar=str(keluar), stdout=out)
    with open(keluar, encoding='utf-8-sig', newline='') as f:
        baris = {r['review_id']: r['jenis_selisih'] for r in csv.DictReader(f, delimiter=';')}
    assert baris == {'r2': 'kebutuhan_beda', 'r3': 'what_beda'}  # r1 sepakat penuh -> tidak ada di daftar
    assert 'Kappa Cohen' in out.getvalue()


# --------------------------------------------------------------------------- penyiap sampel
@pytest.fixture
def data_ulasan(db):
    app = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='x.ikd')
    app2 = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='x.pajak')
    for i in range(30):
        Ulasan.objects.create(aplikasi=app, review_id=f'a{i}', isi_ulasan=f'login gagal nomor {i}',
                              tanggal_ulasan='2026-01-01', skor_bintang=1 + i % 5)
    for i in range(8):
        Ulasan.objects.create(aplikasi=app2, review_id=f'b{i}', isi_ulasan=f'pajak lambat {i}',
                              tanggal_ulasan='2026-01-01', skor_bintang=1)
    Ulasan.objects.create(aplikasi=app, review_id='dibuang', isi_ulasan='bagus', tanggal_ulasan='2026-01-01',
                          skor_bintang=5, status_filter=Ulasan.StatusFilter.DIBUANG)
    return app, app2


def test_sampel_per_aplikasi_tanpa_devset_dan_reproduksibel(data_ulasan, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    dev = tmp_path / 'dev.txt'
    dev.write_text('x.ikd\ta0\nx.ikd\ta1\nx.ikd\ta2\n', encoding='utf-8')
    hasil = []
    for nama in ('s1.csv', 's2.csv'):
        call_command('siapkan_anotasi', per_aplikasi=10, seed=7, devset=str(dev), keluar=str(tmp_path / nama),
                     stdout=StringIO(), stderr=StringIO())
        with open(tmp_path / nama, encoding='utf-8-sig', newline='') as f:
            hasil.append(list(csv.DictReader(f, delimiter=';')))
    assert hasil[0] == hasil[1]  # seed sama -> sampel sama
    rows = hasil[0]
    ids = [r['review_id'] for r in rows]
    assert sum(r['package_name'] == 'x.ikd' for r in rows) == 10
    assert sum(r['package_name'] == 'x.pajak' for r in rows) == 8   # kandidat kurang dari 10: ambil semua
    assert not {'a0', 'a1', 'a2', 'dibuang'} & set(ids)
    assert all(r['what'] == '' and r['ada_kebutuhan'] == '' for r in rows)


def test_sampel_seimbang_bintang(data_ulasan, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    call_command('siapkan_anotasi', per_aplikasi=9, seed=1, strata_bintang='seimbang', devset=str(tmp_path / 'tidak_ada.txt'),
                 keluar=str(tmp_path / 's.csv'), stdout=StringIO(), stderr=StringIO())
    with open(tmp_path / 's.csv', encoding='utf-8-sig', newline='') as f:
        ikd = [int(r['skor_bintang']) for r in csv.DictReader(f, delimiter=';') if r['package_name'] == 'x.ikd']
    assert sum(b <= 2 for b in ikd) == 3 and sum(b == 3 for b in ikd) == 3 and sum(b >= 4 for b in ikd) == 3


def test_who_baku_menyamakan_user_dan_pengguna():
    assert ev.who_baku('User') == ev.who_baku('pengguna SatuSehat') == 'pengguna'


def test_impor_anotasi_format_baari_dan_sakha(tmp_path):
    from django.core.management import call_command
    sakha = tmp_path / 's.csv'
    sakha.write_text('package_name,nama_aplikasi,isi_ulasan,skor_bintang,review_id,relevance,WHO,WHAT,WHY\n'
                     'p,A,susah login,1,r1,yes,user,Memperbaiki login,\n'
                     'p,A,bagus,5,r2,no,,,\n', encoding='utf-8')
    baari = tmp_path / 'b.csv'
    baari.write_text('Relevance;WHO;WHAT;WHY;EVIDENCE;User Story;isi_ulasan\n'
                     'Yes;User;Login susah;;x;y;susah login\nNo;;;;;;bagus\n;;;;;;belum\n', encoding='utf-8')
    out = tmp_path / 'o.csv'
    call_command('impor_anotasi', file=str(baari), acuan=[str(sakha)], keluar=str(out))
    data, belum = ev.muat_anotasi(str(out))
    assert set(data) == {'r1', 'r2'} and data['r1'].objek[0]['what'] == 'Login susah' and not data['r2'].objek
