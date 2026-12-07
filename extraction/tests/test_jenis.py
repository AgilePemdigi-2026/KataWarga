"""Uji klasifikasi jenis kebutuhan (bug/fitur): layanan LLM, komposisi cluster, API, dan UI."""
import json

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from extraction.services import jenis
from extraction.services.llm import LLMRateLimitError
from reviews.models import Aplikasi, Ulasan


class KlienPalsu:
    """Menjawab berdasarkan kata kunci pada prompt; mencatat jumlah panggilan."""

    def __init__(self, jawab=None, galat=None):
        self.jawab, self.galat, self.panggilan = jawab, galat, 0

    def generate_json(self, prompt, schema, *, system_instruction=None):
        self.panggilan += 1
        if self.galat:
            raise self.galat
        if self.jawab is not None:
            return self.jawab(prompt)
        hasil = []
        daftar = json.loads(prompt.split('\n', 1)[1])
        for o in daftar:
            teks = f"{o.get('what', '')} {o.get('ulasan', '')}"
            hasil.append({'id': o['id'], 'jenis': 'bug' if 'error' in teks else 'fitur'})
        return {'hasil': hasil}


class Dasar(TestCase):
    def setUp(self):
        self.app = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='gov.dukcapil.mobile_id')
        self.h = {}
        for kode, what, teks in [('a', 'login tanpa error', 'login error terus'),
                                 ('b', 'ada tombol lupa PIN', 'tidak ada tombol lupa pin'),
                                 ('c', 'verifikasi tanpa error', 'verifikasi error')]:
            u = Ulasan.objects.create(aplikasi=self.app, isi_ulasan=teks, tanggal_ulasan='2026-10-01', skor_bintang=1)
            self.h[kode] = HasilEkstraksi.objects.create(ulasan=u, teks_what=what, evidence=teks)

    def klaster(self, *kode):
        c = Cluster.objects.create(nama_topik='T', jumlah_anggota=len(kode))
        for k in kode:
            ClusterAnggota.objects.create(cluster=c, hasil_ekstraksi=self.h[k])
        return c


class TestLayananJenis(Dasar):
    def test_mengisi_label_dan_idempoten(self):
        k = KlienPalsu()
        r = jenis.isi_jenis(k)
        self.assertEqual((r.diproses, r.bug, r.fitur, r.gagal), (3, 2, 1, 0))
        self.assertEqual(HasilEkstraksi.objects.get(pk=self.h['b'].pk).jenis_kebutuhan, 'FITUR')
        r2 = jenis.isi_jenis(k)
        self.assertEqual(r2.diproses, 0)
        self.assertEqual(k.panggilan, 1)

    def test_jawaban_tidak_valid_diabaikan_dan_tetap_kosong(self):
        k = KlienPalsu(jawab=lambda p: {'hasil': [{'id': str(self.h['a'].pk), 'jenis': 'ngawur'},
                                                  {'id': '99999', 'jenis': 'bug'}]})
        r = jenis.isi_jenis(k)
        self.assertEqual((r.bug, r.fitur, r.gagal), (0, 0, 3))
        self.assertFalse(HasilEkstraksi.objects.exclude(jenis_kebutuhan='').exists())

    def test_dihapus_dilewati_dan_ulangi_menimpa(self):
        self.h['c'].status_validasi = 'DIHAPUS'
        self.h['c'].save()
        self.assertEqual(jenis.isi_jenis(KlienPalsu()).diproses, 2)
        r = jenis.isi_jenis(KlienPalsu(), ulang=True)
        self.assertEqual(r.diproses, 2)

    def test_kelompok_gagal_tidak_menghentikan_yang_lain(self):
        n = {'i': 0}

        def jawab(prompt):
            n['i'] += 1
            if n['i'] == 1:
                raise ValueError('rusak')
            return KlienPalsu().generate_json(prompt, None)
        r = jenis.isi_jenis(KlienPalsu(jawab=jawab), batch=2)
        self.assertEqual((r.diproses, r.gagal, r.bug + r.fitur), (3, 2, 1))

    def test_kuota_habis_berhenti(self):
        r = jenis.isi_jenis(KlienPalsu(galat=LLMRateLimitError('429')), batch=1)
        self.assertTrue(r.berhenti_kuota)
        self.assertEqual((r.bug, r.fitur, r.gagal), (0, 0, 3))

    def test_dry_run_tidak_memanggil_llm(self):
        k = KlienPalsu()
        self.assertEqual(jenis.isi_jenis(k, dry_run=True).diproses, 3)
        self.assertEqual(k.panggilan, 0)


class TestKomposisiCluster(Dasar):
    def test_dominan(self):
        for kode, j in [('a', 'BUG'), ('b', 'FITUR'), ('c', 'BUG')]:
            HasilEkstraksi.objects.filter(pk=self.h[kode].pk).update(jenis_kebutuhan=j)
        self.assertEqual(self.klaster('a', 'c').ringkasan_jenis()['dominan'], 'BUG')
        self.assertEqual(self.klaster('b').ringkasan_jenis()['dominan'], 'FITUR')
        j = self.klaster('a', 'b', 'c').ringkasan_jenis()
        self.assertEqual((j['dominan'], j['bug'], j['fitur'], j['persen_bug']), ('CAMPURAN', 2, 1, 67))

    def test_belum_diklasifikasi_dan_dihapus_tidak_dihitung(self):
        c = self.klaster('a', 'b')
        self.assertEqual(c.ringkasan_jenis()['dominan'], '')
        self.assertEqual(c.ringkasan_jenis()['belum'], 2)
        HasilEkstraksi.objects.filter(pk=self.h['a'].pk).update(jenis_kebutuhan='BUG', status_validasi='DIHAPUS')
        self.assertEqual(Cluster.objects.get(pk=c.pk).ringkasan_jenis()['bug'], 0)


class TestApiDanUi(Dasar):
    def setUp(self):
        super().setUp()
        self.analyst = User.objects.create_user(username='an', email='an@x.id', password='p',
                                                role=User.RolePengguna.ANALYST)
        for kode, j in [('a', 'BUG'), ('b', 'FITUR'), ('c', 'BUG')]:
            HasilEkstraksi.objects.filter(pk=self.h[kode].pk).update(jenis_kebutuhan=j)
        self.c_bug = self.klaster('a', 'c')
        self.c_campur = self.klaster('a', 'b')
        self.c_fitur = self.klaster('b')
        self.client.force_login(self.analyst)

    def test_api_ekstraksi_filter_dan_payload(self):
        d = self.client.get(reverse('extraction:api_ekstraksi_list') + '?jenis=BUG').json()
        self.assertEqual({e['jenis'] for e in d['data']}, {'BUG'})
        self.assertEqual(d['meta']['total'], 2)
        d = self.client.get(reverse('extraction:api_ekstraksi_list')).json()
        self.assertEqual(d['meta']['total'], 3)

    def test_api_jenis_tidak_dikenal_400(self):
        r = self.client.get(reverse('extraction:api_cluster_list') + '?jenis=xyz')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error']['code'], 'permintaan_tidak_valid')

    def test_api_cluster_filter_mengandung_dan_komposisi(self):
        ids = lambda q: {c['id'] for c in self.client.get(reverse('extraction:api_cluster_list') + q).json()['data']}  # noqa: E731
        self.assertEqual(ids('?jenis=BUG'), {self.c_bug.pk, self.c_campur.pk})
        self.assertEqual(ids('?jenis=FITUR'), {self.c_campur.pk, self.c_fitur.pk})
        semua = self.client.get(reverse('extraction:api_cluster_list')).json()['data']
        campur = next(c for c in semua if c['id'] == self.c_campur.pk)
        self.assertEqual(campur['jenis']['dominan'], 'CAMPURAN')

    def test_api_ringkasan_menghitung_jenis(self):
        d = self.client.get(reverse('extraction:api_ringkasan')).json()['data']
        self.assertEqual(d['jenis_kebutuhan'], {'BUG': 2, 'FITUR': 1, 'LAINNYA': 0, 'BELUM': 0})

    def test_ui_cluster_list_filter_dan_badge(self):
        r = self.client.get(reverse('extraction:cluster_list') + '?jenis=FITUR')
        self.assertEqual(r.status_code, 200)
        self.assertEqual({c.pk for c in r.context['page_obj']}, {self.c_campur.pk, self.c_fitur.pk})
        self.assertContains(r, 'Dominan fitur')
        self.assertContains(r, 'Campuran')

    def test_ui_pipeline_filter_jenis_dan_halaman_lain_terender(self):
        r = self.client.get(reverse('extraction:pipeline') + '?jenis=FITUR')
        self.assertEqual({u.pk for u in r.context['page_obj']}, {self.h['b'].ulasan_id})
        self.assertContains(r, 'Request Fitur')
        self.assertEqual(self.client.get(reverse('extraction:pipeline') + '?jenis=ngawur').status_code, 200)
        self.assertEqual(self.client.get(reverse('extraction:cluster_detail', args=[self.c_campur.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('extraction:validasi_list')).status_code, 200)


class TestClusterTanpaAnggota(Dasar):
    def test_cluster_tanpa_anggota_ditandai_dan_filter_kosong_informatif(self):
        c = Cluster.objects.create(nama_topik='Dummy', jumlah_anggota=150)
        self.assertEqual(c.ringkasan_jenis()['total'], 0)
        user = User.objects.create_user(username='an2', email='an2@x.id', password='p',
                                        role=User.RolePengguna.ANALYST)
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('extraction:cluster_list')), 'Tanpa anggota')
        r = self.client.get(reverse('extraction:cluster_list') + '?jenis=BUG')
        self.assertContains(r, 'Tidak ada cluster dengan jenis ini')
        self.assertNotContains(r, 'python manage.py klasifikasi_jenis')


class TestUrutanDanUkuranCluster(Dasar):
    def test_cluster_terbesar_dulu_dan_filter_ukuran(self):
        kecil = self.klaster('a')
        besar = self.klaster('b', 'c')
        user = User.objects.create_user(username='an3', email='an3@x.id', password='p',
                                        role=User.RolePengguna.ANALYST)
        self.client.force_login(user)
        urut = [c.pk for c in self.client.get(reverse('extraction:cluster_list')).context['page_obj']]
        self.assertEqual(urut, [besar.pk, kecil.pk])
        r = self.client.get(reverse('extraction:cluster_list') + '?ukuran=2')
        self.assertEqual([c.pk for c in r.context['page_obj']], [besar.pk])
        self.assertEqual(r.context['selected_ukuran'], '2')
        r = self.client.get(reverse('extraction:cluster_list') + '?ukuran=abc')
        self.assertEqual(r.context['selected_ukuran'], '')


class TestLainnya(Dasar):
    def test_lainnya_diterima_dan_dihitung(self):
        def jawab(prompt):
            return {'hasil': [{'id': str(self.h['a'].pk), 'jenis': 'lainnya'},
                              {'id': str(self.h['b'].pk), 'jenis': 'fitur'},
                              {'id': str(self.h['c'].pk), 'jenis': 'bug'}]}
        r = jenis.isi_jenis(KlienPalsu(jawab=jawab))
        self.assertEqual((r.bug, r.fitur, r.lainnya, r.gagal), (1, 1, 1, 0))
        self.assertEqual(HasilEkstraksi.objects.get(pk=self.h['a'].pk).jenis_kebutuhan, 'LAINNYA')
        self.assertIn('lainnya', jenis.SKEMA_JSON['properties']['hasil']['items']['properties']['jenis']['enum'])

    def test_ringkasan_cluster_memisahkan_lainnya_dari_dominan(self):
        HasilEkstraksi.objects.filter(pk=self.h['c'].pk).update(jenis_kebutuhan='LAINNYA')
        HasilEkstraksi.objects.filter(pk=self.h['a'].pk).update(jenis_kebutuhan='BUG')
        j = self.klaster('a', 'c').ringkasan_jenis()
        self.assertEqual((j['bug'], j['lainnya'], j['dominan'], j['total']), (1, 1, 'BUG', 2))

    def test_api_dan_ui_filter(self):
        HasilEkstraksi.objects.filter(pk=self.h['c'].pk).update(jenis_kebutuhan='LAINNYA')
        user = User.objects.create_user(username='an3', email='an3@x.id', password='p',
                                        role=User.RolePengguna.ANALYST)
        self.client.force_login(user)
        d = self.client.get('/api/v1/ekstraksi/?jenis=LAINNYA').json()
        self.assertEqual({e['jenis'] for e in d['data']}, {'LAINNYA'})
        r = self.client.get(reverse('extraction:pipeline') + '?jenis=LAINNYA')
        self.assertEqual({u.pk for u in r.context['page_obj']}, {self.h['c'].ulasan_id})
        self.assertContains(r, 'Umum')
        # filter cluster hanya menawarkan Bug dan Fitur
        self.assertEqual([k for k, _ in self.client.get(reverse('extraction:cluster_list')).context['jenis_choices']],
                         ['BUG', 'FITUR'])
