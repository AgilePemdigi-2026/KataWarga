"""Uji penamaan cluster oleh LLM: aturan aman (manual/tervalidasi dilewati), idempoten, kegagalan, kuota."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from extraction.services import nama_cluster as nc
from extraction.services.clustering import bentuk_label_topik
from extraction.services.llm import LLMRateLimitError
from reviews.models import Aplikasi, Ulasan


class Klien:
    def __init__(self, jawab=None, galat=None):
        self.jawab, self.galat, self.panggilan, self.prompt = jawab, galat, 0, []

    def generate_json(self, prompt, schema, *, system_instruction=None):
        self.panggilan += 1
        self.prompt.append(prompt)
        if self.galat:
            raise self.galat
        if self.jawab:
            return self.jawab(prompt)
        ids = [b.split('\n')[0].replace('id: ', '').strip() for b in prompt.split('\n\n')[1:]]
        return {'hasil': [{'id': i, 'nama': f'Kode EFIN tidak terkirim {i}'} for i in ids]}


class Dasar(TestCase):
    def setUp(self):
        self.app = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak')

    def buat(self, whats, status=Cluster.StatusCluster.MENUNGGU_VALIDASI, manual=False, heuristik=True):
        hs = []
        for i, w in enumerate(whats):
            u = Ulasan.objects.create(aplikasi=self.app, isi_ulasan=f'ulasan {w} {Ulasan.objects.count()}',
                                      tanggal_ulasan='2026-10-01', skor_bintang=1)
            hs.append(HasilEkstraksi.objects.create(ulasan=u, teks_what=w, evidence=w))
        nama = bentuk_label_topik(hs[0].teks_what, hs[0].teks_why)[:200] if heuristik else 'Nama Lama LLM'
        c = Cluster.objects.create(nama_topik=nama, nama_topik_manual=manual, jumlah_anggota=len(hs),
                                   status_cluster=status, representatif=hs[0])
        for h in hs:
            ClusterAnggota.objects.create(cluster=c, hasil_ekstraksi=h)
        return c


class TestNamaCluster(Dasar):
    def test_mengganti_nama_heuristik_dan_idempoten(self):
        c = self.buat(['giliran mau ngurus npwp', 'kode efin tidak dikirim'])
        k = Klien()
        r = nc.namai_cluster(k)
        self.assertEqual((r.diproses, r.diganti, r.gagal), (1, 1, 0))
        c.refresh_from_db()
        self.assertTrue(c.nama_topik.startswith('Kode EFIN tidak terkirim'))
        self.assertIn('kode efin tidak dikirim', k.prompt[0])
        r2 = nc.namai_cluster(k)
        self.assertEqual(r2.diproses, 0)
        self.assertEqual(k.panggilan, 1)
        self.assertEqual(nc.namai_cluster(k, ulang=True).diproses, 1)

    def test_manual_dan_tervalidasi_tidak_disentuh(self):
        a = self.buat(['otp tidak masuk'], manual=True)
        b = self.buat(['login gagal terus'], status=Cluster.StatusCluster.TERVALIDASI)
        lama = {a.pk: a.nama_topik, b.pk: b.nama_topik}
        k = Klien()
        self.assertEqual(nc.namai_cluster(k, ulang=True).diproses, 0)
        self.assertEqual(k.panggilan, 0)
        for c in (a, b):
            c.refresh_from_db()
            self.assertEqual(c.nama_topik, lama[c.pk])

    def test_nama_tidak_layak_ditolak_dan_nama_lama_dipertahankan(self):
        c = self.buat(['otp tidak masuk'])
        lama = c.nama_topik
        k = Klien(jawab=lambda p: {'hasil': [{'id': str(c.pk), 'nama': 'Aneh'}, {'id': '9999', 'nama': 'Nama Lain Lagi'}]})
        r = nc.namai_cluster(k)
        self.assertEqual((r.diganti, r.gagal), (0, 1))
        c.refresh_from_db()
        self.assertEqual(c.nama_topik, lama)

    def test_bersihkan_nama(self):
        self.assertEqual(nc.bersihkan_nama('  "otp sms tidak masuk." '), 'Otp sms tidak masuk')
        self.assertEqual(len(nc.bersihkan_nama('satu dua tiga empat lima enam tujuh delapan sembilan sepuluh').split()), 9)
        self.assertEqual(nc.bersihkan_nama('Satu'), '')
        self.assertEqual(nc.bersihkan_nama(None), '')

    def test_kelompok_gagal_tidak_menghentikan_yang_lain(self):
        a, b = self.buat(['otp tidak masuk', 'otp sms lama']), self.buat(['login gagal terus'])
        n = {'i': 0}

        def jawab(prompt):
            n['i'] += 1
            if n['i'] == 1:
                raise ValueError('rusak')
            ids = [x.split('\n')[0].replace('id: ', '').strip() for x in prompt.split('\n\n')[1:]]
            return {'hasil': [{'id': i, 'nama': 'Login gagal berulang kali'} for i in ids]}
        r = nc.namai_cluster(Klien(jawab=jawab), batch=1)
        self.assertEqual((r.diganti, r.gagal), (1, 1))

    def test_berhenti_saat_kuota(self):
        self.buat(['otp tidak masuk', 'otp sms lama'])
        r = nc.namai_cluster(Klien(galat=LLMRateLimitError('habis')))
        self.assertTrue(r.berhenti_kuota)
        self.assertEqual(r.diganti, 0)

    def test_command_dry_run_tidak_memanggil_llm(self):
        self.buat(['otp tidak masuk'])
        out = StringIO()
        call_command('namai_cluster', '--dry-run', stdout=out)
        self.assertIn('1 cluster akan dinamai', out.getvalue())
