"""
TDD regression test: satu Cluster hanya boleh memuat ulasan dari SATU Aplikasi
(SATU SEHAT, IKD, M-Pajak tidak pernah dicampur dalam satu cluster/user story).
"""
import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import User
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from extraction.services import clustering, clustering_embedding as ce
from reviews.models import Aplikasi, Ulasan
from stories.services import composer
from stories.views import _decorate_stories


class _EmbedderIdentik(ce.Embedder):
    """Semua teks login punya vektor identik agar hanya partisi aplikasi yang memisahkannya."""
    nama = 'identik'

    def __init__(self):
        self.teks_dikirim = []

    def embed(self, teks_list):
        self.teks_dikirim.extend(teks_list)
        return ce._normalisasi([[1.0, 0.0] if 'login' in t else [0.0, 1.0] for t in teks_list])


def _buat_multi_app_data():
    ss = Aplikasi.objects.create(nama_aplikasi='SATU SEHAT', package_name='com.telkom.tracencare')
    mp = Aplikasi.objects.create(nama_aplikasi='M-Pajak', package_name='id.go.pajak.djp')
    ikd = Aplikasi.objects.create(nama_aplikasi='IKD', package_name='gov.dukcapil.mobile_id')
    for app, jumlah in [(ss, 2), (mp, 2), (ikd, 1)]:
        for i in range(jumlah):
            u = Ulasan.objects.create(
                aplikasi=app,
                review_id=f'{app.package_name}-{i}',
                isi_ulasan=f'tidak bisa login ke aplikasi {i}',
                tanggal_ulasan='2026-10-01',
                skor_bintang=1,
            )
            HasilEkstraksi.objects.create(
                ulasan=u, teks_who='pengguna', teks_what='login ke aplikasi', jenis_kebutuhan='BUG',
            )
    return ss, mp, ikd


@pytest.mark.django_db
def test_embedding_clustering_memisahkan_cluster_per_aplikasi_dan_hemat_embedding(settings):
    settings.CLUSTERING = {
        **settings.CLUSTERING,
        'ambang_embedding': 0.6,
        'pusatkan': True,
        'jeda_embedding_detik': 0.0,
    }
    ss, mp, ikd = _buat_multi_app_data()
    emb = _EmbedderIdentik()

    r = ce.kelompokkan_embedding(distance_threshold=0.6, embedder=emb, pusat=True)
    # 3 aplikasi dengan teks WHAT identik -> HARUS jadi 3 cluster terpisah (tidak pernah 1 cluster campur)
    assert r.cluster_baru == 3
    # Teks WHAT identik tetap hanya di-embed SEKALI lintas aplikasi (hemat kuota Gemini)
    assert len(emb.teks_dikirim) == 1

    clusters = list(Cluster.objects.select_related('aplikasi').prefetch_related('anggota_set__hasil_ekstraksi__ulasan'))
    assert len(clusters) == 3
    app_ids = set()
    for c in clusters:
        assert c.aplikasi_id is not None
        app_ids.add(c.aplikasi_id)
        anggota_apps = {a.hasil_ekstraksi.ulasan.aplikasi_id for a in c.anggota_set.all()}
        assert anggota_apps == {c.aplikasi_id}
    assert app_ids == {ss.pk, mp.pk, ikd.pk}

    # sweep() juga harus menghormati batas per aplikasi (minimal 3 cluster walau ambang sangat longgar)
    baris = ce.sweep([1.5], embedder=emb, pusat=False)
    assert baris[0]['cluster'] == 3


@pytest.mark.django_db
def test_tfidf_clustering_memisahkan_cluster_per_aplikasi():
    ss, mp, ikd = _buat_multi_app_data()
    r = clustering.kelompokkan_ekstraksi(distance_threshold=0.9)
    assert r.cluster_baru == 3
    for c in Cluster.objects.select_related('aplikasi').prefetch_related('anggota_set__hasil_ekstraksi__ulasan'):
        assert c.aplikasi_id is not None
        anggota_apps = {a.hasil_ekstraksi.ulasan.aplikasi_id for a in c.anggota_set.all()}
        assert anggota_apps == {c.aplikasi_id}


@pytest.mark.django_db
def test_api_ui_dan_story_menampilkan_dan_memfilter_aplikasi_cluster(settings):
    settings.CLUSTERING = {**settings.CLUSTERING, 'jeda_embedding_detik': 0.0}
    ss, mp, _ = _buat_multi_app_data()
    ce.kelompokkan_embedding(distance_threshold=0.6, embedder=_EmbedderIdentik(), pusat=True)

    an = User.objects.create_user(username='an_app', email='an@app.id', password='p', role=User.RolePengguna.ANALYST)
    client = Client()
    client.force_login(an)

    # API /api/v1/cluster/ menyertakan nama aplikasi & mendukung filter ?aplikasi=
    res_all = client.get(reverse('extraction:api_cluster_list')).json()
    assert all(c.get('aplikasi') and c.get('package_name') for c in res_all['data'])
    res_mp = client.get(reverse('extraction:api_cluster_list') + f'?aplikasi={mp.package_name}').json()
    assert res_mp['meta']['total'] == 1
    assert res_mp['data'][0]['aplikasi'] == 'M-Pajak'

    # UI /clustering/?aplikasi= memfilter dan menampilkan badge aplikasi
    r_ui = client.get(reverse('extraction:cluster_list') + f'?aplikasi={ss.package_name}')
    assert r_ui.status_code == 200
    assert len(r_ui.context['page_obj']) == 1
    assert 'SATU SEHAT' in r_ui.content.decode()

    # UserStory dari cluster SATU SEHAT membawa label SATU SEHAT dan 100% ulasannya SATU SEHAT
    c_ss = Cluster.objects.get(aplikasi=ss)
    c_ss.status_cluster = Cluster.StatusCluster.TERVALIDASI
    c_ss.save()
    settings.STORY_SCORING = {**settings.STORY_SCORING, 'min_ulasan': 1}
    story = composer.compose_cluster(c_ss)
    _decorate_stories([story])
    assert story.aplikasi_label == 'SATU SEHAT'
    assert story.jumlah_aplikasi == 1
