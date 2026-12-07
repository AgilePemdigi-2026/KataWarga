"""
Views untuk Backlog #7 (Menyusun User Story) dan #8 (Validasi & Persetujuan User Story).

RBAC:
- Requirements Engineer: menyusun dan melihat hasil User Story.
- Product Owner: melihat board, menyetujui, dan mengabaikan User Story.
- Tim Developer: melihat detail User Story dari Sprint Backlog (read-only).
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.decorators import _get_acting_role, role_required
from accounts.models import User
from extraction.models import Cluster, HasilEkstraksi
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory
from stories.services import approval, composer, editing, scoring


def _safe_next_url(request, next_url):
    """Izinkan redirect balik hanya ke host yang sama."""
    if not next_url:
        return None
    if url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


def _decorate_stories(stories):
    """Tambahkan objek & label aplikasi tanpa query tambahan (memakai `cluster.aplikasi` lalu fallback anggota aktif)."""
    for story in stories:
        nama_aplikasi = []
        aplikasi_obj = None
        if story.cluster.aplikasi_id and story.cluster.aplikasi:
            aplikasi_obj = story.cluster.aplikasi
            nama_aplikasi.append(aplikasi_obj.nama_aplikasi)
        for anggota in story.cluster.anggota_set.all():
            he = anggota.hasil_ekstraksi
            if he.status_validasi == 'DIHAPUS':
                continue
            aplikasi = he.ulasan.aplikasi
            if aplikasi_obj is None:
                aplikasi_obj = aplikasi
            if aplikasi.nama_aplikasi not in nama_aplikasi:
                nama_aplikasi.append(aplikasi.nama_aplikasi)
        story.aplikasi_obj = aplikasi_obj
        story.aplikasi_label = (
            nama_aplikasi[0] if nama_aplikasi else "Aplikasi tidak tercatat"
        )
        story.jumlah_aplikasi = len(nama_aplikasi)
        story.jumlah_ulasan = story.cluster.jumlah_anggota
    return stories


def _detail_redirect(pk, next_url=None):
    url = reverse('stories:detail', kwargs={'pk': pk})
    if next_url:
        return redirect(f"{url}?{urlencode({'next': next_url})}")
    return redirect(url)


def _compose_stats():
    return {
        'cluster_siap': Cluster.objects.filter(
            status_cluster=Cluster.StatusCluster.TERVALIDASI,
            user_story__isnull=True,
        ).count(),
        'total_story': UserStory.objects.count(),
        'story_menunggu': UserStory.objects.filter(
            status_persetujuan=UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN
        ).count(),
    }


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def susun_user_story_view(request):
    """
    Halaman /susun-user-story (FR-USR-01, FR-USR-08).
    - GET: Tampilkan tombol 'Susun User Story' dan section #daftar-user-story.
    - POST: Jalankan compose_pending() untuk cluster TERVALIDASI.
    """
    if request.method == 'POST':
        stories_created = composer.compose_pending()
        stories = list(
            UserStory.objects
            .select_related('cluster', 'cluster__aplikasi')
            .prefetch_related('cluster__anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        )
        _decorate_stories(stories)

        if request.headers.get('HX-Request'):
            return render(request, 'stories/partials/_story_list.html', {
                'stories': stories,
                'baru_dibuat': len(stories_created),
            })

        messages.success(
            request,
            f"{len(stories_created)} user story berhasil disusun.",
        )
        return render(request, 'stories/compose.html', {
            'stories': stories,
            'baru_dibuat': len(stories_created),
            **_compose_stats(),
        })

    stories = list(
        UserStory.objects
        .select_related('cluster', 'cluster__aplikasi')
        .prefetch_related('cluster__anggota_set__hasil_ekstraksi__ulasan__aplikasi')
    )
    _decorate_stories(stories)
    return render(request, 'stories/compose.html', {
        'stories': stories,
        **_compose_stats(),
    })


@role_required(User.RolePengguna.PRODUCT_OWNER)
def user_story_board_view(request):
    """
    Halaman /user-story — Papan Kanban ringan (FR-APP-01, FR-APP-07).
    Kolom:
      - To Review (MENUNGGU_PERSETUJUAN)
      - Sprint Backlog (DISETUJUI)
      - Dismissed (DIABAIKAN)
    """
    qs = (
        UserStory.objects
        .select_related('cluster', 'cluster__aplikasi')
        .prefetch_related('cluster__anggota_set__hasil_ekstraksi__ulasan__aplikasi')
    )

    app_filter = request.GET.get('aplikasi', '').strip()
    if app_filter:
        aktif_status = [
            HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI,
            HasilEkstraksi.StatusValidasi.TERVALIDASI,
        ]
        if app_filter.isdigit():
            app_id = int(app_filter)
            qs = qs.filter(
                Q(cluster__aplikasi_id=app_id)
                | Q(
                    cluster__aplikasi__isnull=True,
                    cluster__anggota_set__hasil_ekstraksi__ulasan__aplikasi_id=app_id,
                    cluster__anggota_set__hasil_ekstraksi__status_validasi__in=aktif_status,
                )
            )
        else:
            qs = qs.filter(
                Q(cluster__aplikasi__package_name=app_filter)
                | Q(
                    cluster__aplikasi__isnull=True,
                    cluster__anggota_set__hasil_ekstraksi__ulasan__aplikasi__package_name=app_filter,
                    cluster__anggota_set__hasil_ekstraksi__status_validasi__in=aktif_status,
                )
            )

    prio_filter = request.GET.get('prioritas', '').strip()
    if prio_filter:
        qs = qs.filter(kategori_prioritas=prio_filter.upper())

    qs = qs.order_by('-skor_prioritas').distinct()

    to_review = [
        s for s in qs
        if s.status_persetujuan == UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN
    ]
    sprint_backlog = [
        s for s in qs
        if s.status_persetujuan == UserStory.StatusPersetujuan.DISETUJUI
    ]
    dismissed = [
        s for s in qs
        if s.status_persetujuan == UserStory.StatusPersetujuan.DIABAIKAN
    ]
    _decorate_stories(to_review)
    _decorate_stories(sprint_backlog)
    _decorate_stories(dismissed)

    aplikasi_list = Aplikasi.objects.filter(aktif=True).order_by('nama_aplikasi')

    return render(request, 'stories/board.html', {
        'to_review': to_review,
        'sprint_backlog': sprint_backlog,
        'dismissed': dismissed,
        'aplikasi_list': aplikasi_list,
        'selected_aplikasi': app_filter,
        'selected_prioritas': prio_filter,
        'total_story': len(to_review) + len(sprint_backlog) + len(dismissed),
        'next_url': request.get_full_path(),
    })


@role_required(
    User.RolePengguna.REQUIREMENTS_ENGINEER,
    User.RolePengguna.PRODUCT_OWNER,
    User.RolePengguna.TIM_DEVELOPER,
)
def user_story_detail_view(request, pk):
    """
    Halaman /user-story/<pk> — Detail User Story (FR-APP-02, FR-USR-10).

    Tombol Setujui/Abaikan hanya ditampilkan dan diizinkan untuk Product Owner.
    """
    story = get_object_or_404(
        UserStory.objects.select_related('cluster', 'cluster__aplikasi', 'disunting_oleh'),
        pk=pk,
    )
    acting_role = _get_acting_role(request)

    metrik = scoring.hitung_skor_cluster(story.cluster)
    ulasan_sumber = metrik.get('ulasan_list', [])
    if not ulasan_sumber:
        ulasan_sumber = list(
            Ulasan.objects.filter(
                hasil_ekstraksi_set__cluster_set__cluster=story.cluster,
                hasil_ekstraksi_set__status_validasi__in=[
                    HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI,
                    HasilEkstraksi.StatusValidasi.TERVALIDASI,
                ],
            )
            .select_related('aplikasi')
            .distinct()
        )

    if acting_role == User.RolePengguna.TIM_DEVELOPER:
        back_url = reverse('backlog:list')
        back_label = 'Kembali ke Sprint Backlog'
    elif acting_role == User.RolePengguna.REQUIREMENTS_ENGINEER:
        back_url = reverse('stories:susun')
        back_label = 'Kembali ke Susun User Story'
    else:
        back_url = reverse('stories:board')
        back_label = 'Kembali ke Papan Backlog'

    menunggu = story.status_persetujuan == UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN
    can_edit = (
        acting_role in (
            User.RolePengguna.REQUIREMENTS_ENGINEER,
            User.RolePengguna.PRODUCT_OWNER,
        )
        and menunggu
    )
    riwayat_edit = list(story.riwayat_edit_set.select_related('pengguna').all())

    return render(request, 'stories/detail.html', {
        'story': story,
        'aplikasi_obj': story.cluster.aplikasi_efektif,
        'metrik': metrik,
        'ulasan_sumber': ulasan_sumber,
        'riwayat_edit': riwayat_edit,
        'can_edit': can_edit,
        'can_approve': (
            acting_role == User.RolePengguna.PRODUCT_OWNER and menunggu
        ),
        'can_view_cluster': (
            acting_role == User.RolePengguna.REQUIREMENTS_ENGINEER
        ),
        'back_url': back_url,
        'back_label': back_label,
        'next_url': _safe_next_url(
            request, request.GET.get('next') or request.POST.get('next')
        ),
    })


@role_required(
    User.RolePengguna.REQUIREMENTS_ENGINEER,
    User.RolePengguna.PRODUCT_OWNER,
)
def edit_user_story_view(request, pk):
    """
    POST /user-story/<pk>/edit — Sunting WHO/WHAT/WHY oleh RE atau PO saat MENUNGGU_PERSETUJUAN.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    story = get_object_or_404(UserStory, pk=pk)
    next_url = _safe_next_url(request, request.POST.get('next'))

    try:
        editing.edit_user_story(
            story,
            peran=request.POST.get('peran', ''),
            kebutuhan=request.POST.get('kebutuhan', ''),
            alasan=request.POST.get('alasan', ''),
            catatan=request.POST.get('catatan', ''),
            editor_user=request.user,
        )
    except editing.EditUserStoryError as exc:
        messages.error(request, str(exc))
        return _detail_redirect(pk, next_url)

    messages.success(
        request,
        'User Story berhasil diedit. Versi asli AI dan riwayat perubahan tetap tersimpan.',
    )
    return _detail_redirect(pk, next_url)


@role_required(
    User.RolePengguna.REQUIREMENTS_ENGINEER,
    User.RolePengguna.PRODUCT_OWNER,
)
def pulihkan_user_story_view(request, pk):
    """
    POST /user-story/<pk>/pulihkan — Pulihkan User Story ke versi asli AI atau versi riwayat tertentu.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    story = get_object_or_404(UserStory, pk=pk)
    next_url = _safe_next_url(request, request.POST.get('next'))
    ke_asli = request.POST.get('ke_asli') == '1'
    versi_id = request.POST.get('versi_id') or None

    try:
        editing.pulihkan_user_story(
            story,
            versi_id=versi_id,
            ke_asli=ke_asli,
            editor_user=request.user,
        )
    except editing.EditUserStoryError as exc:
        messages.error(request, str(exc))
        return _detail_redirect(pk, next_url)

    messages.success(request, 'Versi User Story berhasil dipulihkan.')
    return _detail_redirect(pk, next_url)


@role_required(User.RolePengguna.PRODUCT_OWNER)
def user_story_detail_latest_view(request):
    """Pintasan sidebar PO ke User Story yang paling relevan."""
    story = (
        UserStory.objects
        .filter(status_persetujuan=UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN)
        .order_by('-skor_prioritas', '-tanggal_disusun')
        .first()
    )
    if story is None:
        story = UserStory.objects.order_by('-tanggal_disusun').first()

    if story is None:
        messages.info(
            request,
            'Belum ada User Story. Minta Requirements Engineer menyusunnya '
            'dari cluster yang sudah tervalidasi.',
        )
        return redirect('stories:board')

    return redirect('stories:detail', pk=story.pk)


@role_required(User.RolePengguna.PRODUCT_OWNER)
def setujui_view(request, pk):
    """
    POST /user-story/<pk>/setujui (FR-APP-03, FR-SIM-04).
    Hanya untuk PRODUCT_OWNER.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    story = get_object_or_404(UserStory, pk=pk)
    next_url = _safe_next_url(request, request.POST.get('next'))

    try:
        approval.setujui_user_story(story, validator_user=request.user)
    except approval.ApprovalError:
        messages.error(request, 'Gagal menyimpan ke backlog')
        if request.headers.get('HX-Request'):
            return HttpResponse('Gagal menyimpan ke backlog', status=400)
        return redirect('stories:detail', pk=pk)

    messages.success(request, 'User story berhasil disimpan ke backlog')
    tujuan = next_url or reverse('backlog:list')

    if request.headers.get('HX-Request'):
        response = HttpResponse(status=200)
        response['HX-Redirect'] = tujuan
        return response

    return redirect(tujuan)


@role_required(User.RolePengguna.PRODUCT_OWNER)
def abaikan_view(request, pk):
    """
    POST /user-story/<pk>/abaikan (FR-APP-04).
    Hanya untuk PRODUCT_OWNER. Status -> DIABAIKAN.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    story = get_object_or_404(
        UserStory.objects.select_related('cluster', 'cluster__aplikasi', 'disunting_oleh'),
        pk=pk,
    )
    alasan = request.POST.get('alasan', '')
    next_url = _safe_next_url(request, request.POST.get('next'))
    try:
        approval.abaikan_user_story(story, alasan=alasan)
    except approval.ApprovalError as exc:
        messages.error(request, str(exc))
        if request.headers.get('HX-Request'):
            return HttpResponse(str(exc), status=400)
        return _detail_redirect(pk, next_url)

    messages.info(request, 'User story telah diabaikan.')

    if request.headers.get('HX-Request'):
        metrik = scoring.hitung_skor_cluster(story.cluster)
        return render(request, 'stories/detail.html', {
            'story': story,
            'aplikasi_obj': story.cluster.aplikasi_efektif,
            'metrik': metrik,
            'ulasan_sumber': metrik.get('ulasan_list', []),
            'riwayat_edit': list(story.riwayat_edit_set.select_related('pengguna').all()),
            'can_edit': False,
            'can_approve': False,
            'can_view_cluster': False,
            'back_url': reverse('stories:board'),
            'back_label': 'Kembali ke Papan Backlog',
            'next_url': next_url,
        })

    return redirect(next_url or reverse('stories:detail', kwargs={'pk': pk}))
