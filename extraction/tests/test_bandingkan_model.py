from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from extraction.models import HasilEkstraksi
from extraction.services.base import Ekstraktor, HasilEkstrak
from extraction.services.llm import LLMConfigError
from reviews.models import Aplikasi, Ulasan


class Palsu(Ekstraktor):
    nama, model = 'palsu', 'm1'

    def ekstrak(self, teks):
        return [HasilEkstrak(what='login error', who='pengguna', why='')] if 'login' in teks else []


def _get(nama):
    if nama == 'kampus':
        raise LLMConfigError('LLM_BASE_URL belum diisi')
    return Palsu()


class TestBandingkanModel(TestCase):
    def setUp(self):
        app = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='p')
        for i, t in enumerate(['login error', 'bagus sekali', 'login gagal terus']):
            Ulasan.objects.create(aplikasi=app, isi_ulasan=t, tanggal_ulasan='2026-10-01', skor_bintang=1,
                                  status_filter=Ulasan.StatusFilter.LOLOS)
        self.re = User.objects.create_user(username='re', email='re@x.id', password='p',
                                           role=User.RolePengguna.REQUIREMENTS_ENGINEER)
        self.an = User.objects.create_user(username='an', email='an@x.id', password='p',
                                           role=User.RolePengguna.ANALYST)
        self.url = reverse('extraction:bandingkan_model')

    def test_hanya_re(self):
        self.client.force_login(self.an)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_form_get(self):
        self.client.force_login(self.re)
        self.assertContains(self.client.get(self.url), 'Jalankan perbandingan')

    @patch('extraction.views.registry.get_ekstraktor', side_effect=_get)
    def test_post_tanpa_menulis_db_dan_menampilkan_galat_model_yang_gagal(self, _):
        self.client.force_login(self.re)
        r = self.client.post(self.url, {'jumlah': 3, 'seed': 1})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'login error')
        self.assertContains(r, 'LLM_BASE_URL belum diisi')
        self.assertContains(r, 'Tidak ada kebutuhan terdeteksi')
        self.assertEqual(HasilEkstraksi.objects.count(), 0)
        self.assertEqual(r.context['hasil']['n'], 3)

    @patch('extraction.views.registry.get_ekstraktor', side_effect=_get)
    def test_jumlah_dibatasi(self, _):
        self.client.force_login(self.re)
        r = self.client.post(self.url, {'jumlah': 999, 'model': 'gemini'})
        self.assertEqual(r.context['hasil']['n'], 3)  # hanya 3 ulasan tersedia, dan tidak melebihi batas


class TestLlmCheck(TestCase):
    def test_ok_dan_gagal(self):
        from io import StringIO
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from extraction.services.llm import LLMTimeoutError

        class K:
            model = 'gemma4:12b'
            def daftar_model(self): return ['gemma4:12b']
            def generate_json(self, *a, **k): return {'balasan': 'halo'}

        out = StringIO()
        with patch('extraction.management.commands.llm_check.get_llm_client', return_value=K()):
            call_command('llm_check', '--daftar-model', stdout=out)
        self.assertIn('OK gemma4:12b', out.getvalue())
        with patch('extraction.management.commands.llm_check.get_llm_client', side_effect=LLMTimeoutError('lambat')):
            with self.assertRaises(CommandError):
                call_command('llm_check', stdout=StringIO())
