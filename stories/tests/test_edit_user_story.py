"""
TDD tests untuk:
1. Fitur edit User Story (WHO/WHAT/WHY, WHY opsional) oleh RE dan PO saat MENUNGGU_PERSETUJUAN.
2. Label Disunting (Edited), riwayat edit (RiwayatEditUserStory), dan pemulihan ke versi sebelumnya / versi AI.
3. Ikon + label aplikasi di halaman User Story, Board, Susun User Story, Cluster, dan Backlog.
"""
from datetime import date
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import User
from backlog.models import BacklogItem
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory


def _buat_user(username, role):
    return User.objects.create_user(
        username=username,
        email=f'{username}@katawarga.test',
        password='Password123!',
        role=role,
        is_active=True,
    )


def _buat_story_lengkap(
    *,
    nama_app='SATU SEHAT',
    package_name='com.telkom.tracencare',
    peran='pengguna',
    kebutuhan='mengunduh sertifikat vaksin',
    alasan='sangat perlu',
    status=UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN,
):
    app, _ = Aplikasi.objects.get_or_create(
        package_name=package_name,
        defaults={'nama_aplikasi': nama_app, 'aktif': True},
    )
    cluster = Cluster.objects.create(
        aplikasi=app,
        nama_topik=f'Topik {nama_app}',
        jumlah_anggota=5,
        skor_signifikansi=Decimal('5.00'),
        status_cluster=Cluster.StatusCluster.TERVALIDASI,
    )
    for i in range(5):
        ulasan = Ulasan.objects.create(
            aplikasi=app,
            username_reviewer=f'user_{package_name}_{i}',
            isi_ulasan=f'Keluhan {nama_app} nomor {i} soal {kebutuhan}',
            tanggal_ulasan=date(2026, 12, 1),
            skor_bintang=1,
            status_filter=Ulasan.StatusFilter.LOLOS,
        )
        he = HasilEkstraksi.objects.create(
            ulasan=ulasan,
            teks_who=peran,
            teks_what=kebutuhan,
            teks_why=alasan,
            skor_confidence=Decimal('0.9000'),
            status_validasi=HasilEkstraksi.StatusValidasi.TERVALIDASI,
        )
        ClusterAnggota.objects.create(cluster=cluster, hasil_ekstraksi=he)

    story = UserStory.objects.create(
        cluster=cluster,
        peran=peran,
        kebutuhan=kebutuhan,
        alasan=alasan,
        skor_prioritas=Decimal('55.00'),
        kategori_prioritas=UserStory.LevelPrioritas.SEDANG,
        status_persetujuan=status,
    )
    return app, cluster, story


@pytest.mark.django_db
class TestEditDanRiwayatUserStoryService:
    def test_edit_simpan_snapshot_asli_kosongkan_why_dan_catat_riwayat(self):
        from stories.models import RiwayatEditUserStory
        from stories.services.editing import edit_user_story

        re_user = _buat_user('re_edit', User.RolePengguna.REQUIREMENTS_ENGINEER)
        _, _, story = _buat_story_lengkap(
            peran='pengguna',
            kebutuhan='mengunduh sertifikat vaksin',
            alasan='sangat perlu',
        )

        assert story.sudah_disunting is False
        skor_awal = story.skor_prioritas

        hasil = edit_user_story(
            story,
            peran='pengguna SATU SEHAT',
            kebutuhan='mengunduh sertifikat vaksin COVID-19',
            alasan='',  # WHY dikosongkan
            catatan='Hapus WHY tidak akurat dari ulasan',
            editor_user=re_user,
        )

        hasil.refresh_from_db()
        assert hasil.peran == 'pengguna SATU SEHAT'
        assert hasil.kebutuhan == 'mengunduh sertifikat vaksin COVID-19'
        assert hasil.alasan == ''
        assert hasil.kalimat == 'Sebagai pengguna SATU SEHAT, saya ingin mengunduh sertifikat vaksin COVID-19'
        assert hasil.skor_prioritas == skor_awal

        # Snapshot asli AI terjaga
        assert hasil.pernah_disunting is True
        assert hasil.sudah_disunting is True
        assert hasil.peran_asli == 'pengguna'
        assert hasil.kebutuhan_asli == 'mengunduh sertifikat vaksin'
        assert hasil.alasan_asli == 'sangat perlu'
        assert hasil.disunting_oleh == re_user
        assert hasil.tanggal_disunting is not None

        # Riwayat versi #1 tercatat
        riwayat = list(RiwayatEditUserStory.objects.filter(user_story=hasil))
        assert len(riwayat) == 1
        assert riwayat[0].versi == 1
        assert riwayat[0].aksi == RiwayatEditUserStory.Aksi.SUNTING
        assert riwayat[0].alasan_sebelum == 'sangat perlu'
        assert riwayat[0].alasan_sesudah == ''
        assert riwayat[0].pengguna == re_user
        assert riwayat[0].catatan == 'Hapus WHY tidak akurat dari ulasan'

    def test_multi_edit_pulihkan_versi_dan_pulihkan_asli_ai(self):
        from stories.models import RiwayatEditUserStory
        from stories.services.editing import edit_user_story, pulihkan_user_story

        re_user = _buat_user('re_v', User.RolePengguna.REQUIREMENTS_ENGINEER)
        po_user = _buat_user('po_v', User.RolePengguna.PRODUCT_OWNER)
        _, _, story = _buat_story_lengkap(
            peran='pengguna',
            kebutuhan='login ke aplikasi',
            alasan='biar gampang',
        )

        # Edit #1 oleh RE
        edit_user_story(
            story,
            peran='pengguna SATU SEHAT',
            kebutuhan='melakukan login dengan stabil',
            alasan='',
            editor_user=re_user,
        )
        # Edit #2 oleh PO
        edit_user_story(
            story,
            peran='warga',
            kebutuhan='masuk ke akun SATU SEHAT tanpa galat',
            alasan='dapat mengakses riwayat kesehatan',
            editor_user=po_user,
        )

        # Snapshot asli AI tidak boleh tertimpa oleh edit #2
        story.refresh_from_db()
        assert story.peran_asli == 'pengguna'
        assert story.kebutuhan_asli == 'login ke aplikasi'
        assert story.alasan_asli == 'biar gampang'

        v1 = RiwayatEditUserStory.objects.get(user_story=story, versi=1)
        assert RiwayatEditUserStory.objects.filter(user_story=story).count() == 2

        # Pulihkan ke versi #1
        pulihkan_user_story(story, versi_id=v1.pk, editor_user=re_user)
        story.refresh_from_db()
        assert story.peran == 'pengguna SATU SEHAT'
        assert story.kebutuhan == 'melakukan login dengan stabil'
        assert story.alasan == ''
        assert story.sudah_disunting is True

        v3 = RiwayatEditUserStory.objects.get(user_story=story, versi=3)
        assert v3.aksi == RiwayatEditUserStory.Aksi.PULIHKAN

        # Pulihkan ke versi asli AI
        pulihkan_user_story(story, ke_asli=True, editor_user=po_user)
        story.refresh_from_db()
        assert story.peran == 'pengguna'
        assert story.kebutuhan == 'login ke aplikasi'
        assert story.alasan == 'biar gampang'
        assert story.sudah_disunting is False  # kembali sama persis dengan versi AI
        assert RiwayatEditUserStory.objects.filter(user_story=story).count() == 4

    def test_validasi_guard_dan_isolasi_idor_riwayat(self):
        from stories.models import RiwayatEditUserStory
        from stories.services.editing import EditUserStoryError, edit_user_story, pulihkan_user_story

        re_user = _buat_user('re_guard', User.RolePengguna.REQUIREMENTS_ENGINEER)
        _, _, story_a = _buat_story_lengkap(
            nama_app='SATU SEHAT', package_name='com.telkom.tracencare',
        )
        _, _, story_b = _buat_story_lengkap(
            nama_app='IKD', package_name='gov.dukcapil.mobile_id',
        )
        _, _, story_approved = _buat_story_lengkap(
            nama_app='M-Pajak',
            package_name='id.go.pajak.mpajak',
            status=UserStory.StatusPersetujuan.DISETUJUI,
        )

        # WHAT kosong ditolak
        with pytest.raises(EditUserStoryError):
            edit_user_story(story_a, peran='pengguna', kebutuhan='   ', alasan='', editor_user=re_user)

        # WHO kosong ditolak
        with pytest.raises(EditUserStoryError):
            edit_user_story(story_a, peran='', kebutuhan='unduh vaksin', alasan='', editor_user=re_user)

        # Tidak ada perubahan ditolak
        with pytest.raises(EditUserStoryError):
            edit_user_story(
                story_a,
                peran=story_a.peran,
                kebutuhan=story_a.kebutuhan,
                alasan=story_a.alasan,
                editor_user=re_user,
            )

        # Story DISETUJUI terkunci
        with pytest.raises(EditUserStoryError):
            edit_user_story(
                story_approved,
                peran='wajib pajak',
                kebutuhan='ubah teks setelah disetujui',
                alasan='',
                editor_user=re_user,
            )

        # IDOR: tidak bisa pulihkan story_b memakai riwayat milik story_a
        edit_user_story(story_a, peran='warga', kebutuhan='kebutuhan A baru', alasan='', editor_user=re_user)
        riwayat_a = RiwayatEditUserStory.objects.get(user_story=story_a, versi=1)
        with pytest.raises(EditUserStoryError):
            pulihkan_user_story(story_b, versi_id=riwayat_a.pk, editor_user=re_user)


@pytest.mark.django_db
class TestEditUserStoryViewsDanRBAC:
    def test_re_dan_po_bisa_edit_dan_pulihkan_sedangkan_dev_analyst_403(self):
        re_user = _buat_user('re_view', User.RolePengguna.REQUIREMENTS_ENGINEER)
        po_user = _buat_user('po_view', User.RolePengguna.PRODUCT_OWNER)
        dev_user = _buat_user('dev_view', User.RolePengguna.TIM_DEVELOPER)
        analyst_user = _buat_user('analyst_view', User.RolePengguna.ANALYST)
        _, _, story = _buat_story_lengkap(
            nama_app='M-Pajak',
            package_name='id.go.pajak.mpajak',
            peran='pengguna',
            kebutuhan='membuat NPWP',
            alasan='tidak jelas',
        )

        edit_url = reverse('stories:edit', kwargs={'pk': story.pk})
        pulihkan_url = reverse('stories:pulihkan', kwargs={'pk': story.pk})
        detail_url = reverse('stories:detail', kwargs={'pk': story.pk})

        # Developer dan Analyst ditolak 403
        for forbidden_user in (dev_user, analyst_user):
            c = Client()
            c.force_login(forbidden_user)
            assert c.post(edit_url, {'peran': 'x', 'kebutuhan': 'y', 'alasan': ''}).status_code == 403
            assert c.post(pulihkan_url, {'ke_asli': '1'}).status_code == 403

        # RE edit dan kosongkan WHY
        c_re = Client()
        c_re.force_login(re_user)
        resp = c_re.post(edit_url, {
            'peran': 'wajib pajak',
            'kebutuhan': 'mendaftar NPWP secara daring',
            'alasan': '',
            'catatan': 'Rapikan kalimat dan hapus WHY ngawur',
        })
        assert resp.status_code == 302
        story.refresh_from_db()
        assert story.sudah_disunting is True
        assert story.alasan == ''

        # Detail menampilkan badge Edited, tombol Edit User Story, dan Riwayat Edit (tanpa kata Sunting)
        detail_html = c_re.get(detail_url).content.decode('utf-8')
        assert 'Edited' in detail_html
        assert 'Edit User Story' in detail_html
        assert 'Riwayat Edit' in detail_html
        assert 'Versi Asli (AI)' in detail_html
        assert 'Rapikan kalimat dan hapus WHY ngawur' in detail_html
        assert 'Sunting' not in detail_html
        assert 'Disunting' not in detail_html

        # PO juga bisa edit dan melihat badge Edited di board
        c_po = Client()
        c_po.force_login(po_user)
        board_html = c_po.get(reverse('stories:board')).content.decode('utf-8')
        assert 'Edited' in board_html
        assert 'Disunting' not in board_html

        resp_po = c_po.post(edit_url, {
            'peran': 'wajib pajak pribadi',
            'kebutuhan': 'mendaftar NPWP secara daring',
            'alasan': 'memenuhi kewajiban pajak',
        })
        assert resp_po.status_code == 302
        story.refresh_from_db()
        assert story.peran == 'wajib pajak pribadi'

        # PO pulihkan ke versi asli AI
        resp_restore = c_po.post(pulihkan_url, {'ke_asli': '1'})
        assert resp_restore.status_code == 302
        story.refresh_from_db()
        assert story.peran == 'pengguna'
        assert story.alasan == 'tidak jelas'
        assert story.sudah_disunting is False


@pytest.mark.django_db
class TestIconAplikasiDiSemuaHalaman:
    def test_logo_dan_label_aplikasi_tampil_di_stories_clustering_dan_backlog(self):
        re_user = _buat_user('re_icon', User.RolePengguna.REQUIREMENTS_ENGINEER)
        po_user = _buat_user('po_icon', User.RolePengguna.PRODUCT_OWNER)
        dev_user = _buat_user('dev_icon', User.RolePengguna.TIM_DEVELOPER)

        _, _, s_ss = _buat_story_lengkap(
            nama_app='SATU SEHAT',
            package_name='com.telkom.tracencare',
        )
        _, _, s_ikd = _buat_story_lengkap(
            nama_app='IKD',
            package_name='gov.dukcapil.mobile_id',
        )
        _, _, s_mpajak = _buat_story_lengkap(
            nama_app='M-Pajak',
            package_name='id.go.pajak.mpajak',
            status=UserStory.StatusPersetujuan.DISETUJUI,
        )
        BacklogItem.objects.create(user_story=s_mpajak)

        # 1. User Story Detail (SATU SEHAT)
        c_re = Client()
        c_re.force_login(re_user)
        html_detail = c_re.get(reverse('stories:detail', kwargs={'pk': s_ss.pk})).content.decode('utf-8')
        assert 'logosatusehat.svg' in html_detail
        assert 'SATU SEHAT' in html_detail

        # 2. Susun User Story (RE)
        html_susun = c_re.get(reverse('stories:susun')).content.decode('utf-8')
        assert 'logosatusehat.svg' in html_susun
        assert 'logoikd.svg' in html_susun
        assert 'logopajak.svg' in html_susun

        # 3. Cluster List (RE)
        html_cluster = c_re.get(reverse('extraction:cluster_list')).content.decode('utf-8')
        assert 'logosatusehat.svg' in html_cluster
        assert 'logoikd.svg' in html_cluster
        assert 'logopajak.svg' in html_cluster

        # 4. PO Board
        c_po = Client()
        c_po.force_login(po_user)
        html_board = c_po.get(reverse('stories:board')).content.decode('utf-8')
        assert 'logosatusehat.svg' in html_board
        assert 'logoikd.svg' in html_board
        assert 'logopajak.svg' in html_board

        # 5. Sprint Backlog (Tim Developer)
        c_dev = Client()
        c_dev.force_login(dev_user)
        html_backlog = c_dev.get(reverse('backlog:list')).content.decode('utf-8')
        assert 'logopajak.svg' in html_backlog
        assert 'M-Pajak' in html_backlog


@pytest.mark.django_db
class TestRegresiReviewBugDanEfisiensi:
    def test_approve_tidak_menimpa_edit_dan_guard_state_setujui_abaikan(self):
        from stories.services.approval import ApprovalError, abaikan_user_story, setujui_user_story
        from stories.services.editing import edit_user_story

        re_user = _buat_user('re_race', User.RolePengguna.REQUIREMENTS_ENGINEER)
        po_user = _buat_user('po_race', User.RolePengguna.PRODUCT_OWNER)
        _, _, story = _buat_story_lengkap(
            peran='pengguna', kebutuhan='unduh vaksin', alasan='ngawur',
        )

        # PO memegang objek stale sebelum RE mengedit
        stale_story = UserStory.objects.get(pk=story.pk)
        edit_user_story(
            story,
            peran='warga',
            kebutuhan='mengunduh sertifikat vaksin resmi',
            alasan='',
            editor_user=re_user,
        )

        # PO menyetujui memakai instance stale: hasil edit RE TIDAK boleh tertimpa
        setujui_user_story(stale_story, validator_user=po_user)
        story.refresh_from_db()
        assert story.status_persetujuan == UserStory.StatusPersetujuan.DISETUJUI
        assert story.peran == 'warga'
        assert story.kebutuhan == 'mengunduh sertifikat vaksin resmi'
        assert story.alasan == ''
        assert story.pernah_disunting is True

        # Story yang sudah DISETUJUI tidak boleh diabaikan
        with pytest.raises(ApprovalError):
            abaikan_user_story(story, alasan='batal')

        # Story yang sudah DIABAIKAN tidak boleh disetujui
        _, _, story2 = _buat_story_lengkap(
            nama_app='IKD', package_name='gov.dukcapil.race',
        )
        abaikan_user_story(story2, alasan='duplikat')
        with pytest.raises(ApprovalError):
            setujui_user_story(story2, validator_user=po_user)

    def test_versi_id_oversized_dan_tidak_ada_duplikat_versi_aktif(self):
        from stories.services.editing import EditUserStoryError, edit_user_story, pulihkan_user_story

        re_user = _buat_user('re_ovf', User.RolePengguna.REQUIREMENTS_ENGINEER)
        _, _, story = _buat_story_lengkap(peran='pengguna', kebutuhan='login stabil', alasan='cepat')
        edit_user_story(story, peran='warga', kebutuhan='login stabil', alasan='', editor_user=re_user)

        # Oversized integer tidak boleh memicu OverflowError / 500
        with pytest.raises(EditUserStoryError):
            pulihkan_user_story(story, versi_id=10**30, editor_user=re_user)

        # Pulihkan ke AI asli -> badge 'Versi aktif' harus muncul TEPAT 1 kali di HTML
        pulihkan_user_story(story, ke_asli=True, editor_user=re_user)
        c_re = Client()
        c_re.force_login(re_user)
        html = c_re.get(reverse('stories:detail', kwargs={'pk': story.pk})).content.decode('utf-8')
        assert html.count('Versi aktif') == 1

    def test_filter_aplikasi_board_dan_pipeline_serta_perbandingan_seed_dan_tfidf_kosong(self):
        from extraction.services import clustering, perbandingan

        re_user = _buat_user('re_flt', User.RolePengguna.REQUIREMENTS_ENGINEER)
        po_user = _buat_user('po_flt', User.RolePengguna.PRODUCT_OWNER)
        app_ss, c_ss, _ = _buat_story_lengkap(nama_app='SATU SEHAT', package_name='com.telkom.tracencare')
        app_ikd, c_ikd, _ = _buat_story_lengkap(nama_app='IKD', package_name='gov.dukcapil.mobile_id')

        # Board filter ?aplikasi= memfilter tepat per aplikasi
        c_po = Client()
        c_po.force_login(po_user)
        board_html = c_po.get(reverse('stories:board'), {'aplikasi': app_ss.package_name}).content.decode('utf-8')
        assert c_ss.nama_topik in board_html
        assert c_ikd.nama_topik not in board_html

        # Pipeline filter ?aplikasi= ikut memfilter #hasil-cluster
        c_re = Client()
        c_re.force_login(re_user)
        pipe_html = c_re.get(reverse('extraction:pipeline'), {'aplikasi': app_ikd.package_name}).content.decode('utf-8')
        assert c_ikd.nama_topik in pipe_html
        assert c_ss.nama_topik not in pipe_html

        # GET bandingkan-model mengisi default seed=42
        bm_html = c_re.get(reverse('extraction:bandingkan_model')).content.decode('utf-8')
        assert 'value="42"' in bm_html

        # parse_parameter_banding menerima string tunggal tanpa memecah per karakter
        _, _, pilihan, _ = perbandingan.parse_parameter_banding({'model': 'gemini'})
        assert pilihan == ['gemini']

        # TF-IDF empty vocabulary (stopword semua) tidak crash -> fallback singleton
        u1 = Ulasan.objects.create(
            aplikasi=app_ss, isi_ulasan='tes', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
        )
        u2 = Ulasan.objects.create(
            aplikasi=app_ss, isi_ulasan='tes2', tanggal_ulasan=date(2026, 12, 1), skor_bintang=1,
        )
        h1 = HasilEkstraksi.objects.create(ulasan=u1, teks_what='dan di ke', teks_why='')
        h2 = HasilEkstraksi.objects.create(ulasan=u2, teks_what='yang ini itu', teks_why='')
        res = clustering.kelompokkan_ekstraksi(
            queryset=HasilEkstraksi.objects.filter(pk__in=[h1.pk, h2.pk]),
        )
        assert res.cluster_baru == 2

