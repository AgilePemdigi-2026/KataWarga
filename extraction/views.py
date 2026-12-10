"""
Views untuk Extraction Pipeline, Clustering, dan Validasi Hasil Ekstraksi.

RBAC:
- Requirements Engineer: melihat/menjalankan pipeline, membandingkan model, dan memantau cluster.
- Analyst: melihat pipeline (read-only) dan memvalidasi cluster.
- Product Owner/Tim Developer: tidak memiliki akses ke area ini.
"""
import logging

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import _get_acting_role, role_required
from accounts.models import User
from extraction.models import Cluster, ClusterAnggota, HasilEkstraksi, JobPipeline, NotifikasiPipeline
from extraction.services import job_pipeline, perbandingan, registry, validation
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory

logger = logging.getLogger('extraction.pipeline')

# Filter jenis di daftar cluster: LAINNYA (bukan kebutuhan spesifik) tidak di-cluster, jadi tidak ditawarkan.
JENIS_CLUSTER_CHOICES = [
    (k, v) for k, v in HasilEkstraksi.JenisKebutuhan.choices
    if k in Cluster.JENIS_FILTER_CLUSTER
]

ROLE_MONITOR = (
    User.RolePengguna.REQUIREMENTS_ENGINEER,
    User.RolePengguna.ANALYST,
)

MODEL_BANDING = perbandingan.MODEL_BANDING
BATAS_SAMPEL_BANDING = perbandingan.BATAS_SAMPEL_BANDING


def _info_ekstraktor_aktif():
    nama = settings.EXTRACTION.get('ekstraktor', 'aturan')
    if nama == 'kampus':
        model = settings.LLM_KAMPUS.get('model') or 'LLM kampus'
        return nama, model, f'LLM Kampus · {model}'
    if nama == 'gemini':
        model = settings.LLM.get('model') or 'Gemini'
        return nama, model, f'Gemini · {model}'
    return nama, 'baseline regex', 'Aturan (baseline regex — non-LLM)'


def _pipeline_stats():
    return {
        'total_ulasan': Ulasan.objects.count(),
        'ulasan_lolos': Ulasan.objects.filter(
            status_filter=Ulasan.StatusFilter.LOLOS
        ).count(),
        'ulasan_dibuang': Ulasan.objects.filter(
            status_filter=Ulasan.StatusFilter.DIBUANG
        ).count(),
        'total_ekstraksi': HasilEkstraksi.objects.count(),
        'cluster_menunggu': Cluster.objects.filter(
            status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI
        ).count(),
        'cluster_tervalidasi': Cluster.objects.filter(
            status_cluster=Cluster.StatusCluster.TERVALIDASI
        ).count(),
    }


@role_required(*ROLE_MONITOR)
def pipeline_view(request):
    """
    Halaman /ekstraksi/ (FR-EKS-02, FR-EKS-13).

    Menampilkan review asli, status filter, hasil WHO/WHAT/WHY, dan cluster.
    Requirements Engineer dapat menjalankan ekstraksi + clustering; Analyst
    hanya memantau (read-only).
    """
    acting_role = _get_acting_role(request)

    ulasan_qs = (
        Ulasan.objects
        .select_related('aplikasi')
        .prefetch_related('hasil_ekstraksi_set__cluster_set__cluster')
        .order_by('-tanggal_ulasan', '-id')
    )

    selected_app = request.GET.get('aplikasi', '').strip()
    selected_status = request.GET.get('status', '').strip()
    selected_jenis = request.GET.get('jenis', '').strip().upper()
    query = request.GET.get('q', '').strip()

    if selected_app:
        ulasan_qs = ulasan_qs.filter(aplikasi__package_name=selected_app)
    if selected_status in dict(Ulasan.StatusFilter.choices):
        ulasan_qs = ulasan_qs.filter(status_filter=selected_status)
    else:
        selected_status = ''
    if selected_jenis in dict(HasilEkstraksi.JenisKebutuhan.choices):
        ulasan_qs = ulasan_qs.filter(hasil_ekstraksi_set__jenis_kebutuhan=selected_jenis).distinct()
    else:
        selected_jenis = ''
    if query:
        ulasan_qs = ulasan_qs.filter(isi_ulasan__icontains=query)

    paginator = Paginator(ulasan_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    clusters_qs = (
        Cluster.objects
        .select_related('aplikasi', 'representatif__ulasan__aplikasi')
        .prefetch_related('anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        .order_by('-jumlah_anggota', '-id')
    )
    if selected_app:
        clusters_qs = clusters_qs.untuk_aplikasi(selected_app)
    clusters = clusters_qs[:8]

    can_run = acting_role == User.RolePengguna.REQUIREMENTS_ENGINEER
    notifikasi_pipeline = (
        list(NotifikasiPipeline.objects.filter(dibaca=False).select_related('aplikasi')[:5])
        if can_run
        else []
    )
    aktif = job_pipeline.job_aktif()
    terakhir = None if aktif else job_pipeline.job_terakhir_baru()
    eks_nama, eks_model, eks_label = _info_ekstraktor_aktif()
    jumlah_aturan = HasilEkstraksi.objects.filter(nama_ekstraktor='aturan').count()

    return render(request, 'extraction/pipeline.html', {
        'page_obj': page_obj,
        'clusters': clusters,
        'apps': Aplikasi.objects.filter(aktif=True).order_by('nama_aplikasi'),
        'stats': _pipeline_stats(),
        'selected_app': selected_app,
        'selected_status': selected_status,
        'selected_jenis': selected_jenis,
        'jenis_choices': HasilEkstraksi.JenisKebutuhan.choices,
        'query': query,
        'status_choices': Ulasan.StatusFilter.choices,
        'can_run': can_run,
        'notifikasi_pipeline': notifikasi_pipeline,
        'job_aktif': aktif,
        'job_terakhir': terakhir,
        'ekstraktor_aktif_nama': eks_nama,
        'ekstraktor_aktif_model': eks_model,
        'ekstraktor_aktif_label': eks_label,
        'jumlah_aturan': jumlah_aturan,
        'pilihan_jumlah_scrape': job_pipeline.PILIHAN_JUMLAH_SCRAPE,
        'default_jumlah_scrape': job_pipeline.DEFAULT_JUMLAH_SCRAPE,
    })


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def baca_notifikasi_view(request, pk):
    """POST /ekstraksi/notifikasi/<pk>/baca/ — tandai notifikasi kegagalan pipeline dibaca (RE only)."""
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')
    notif = get_object_or_404(NotifikasiPipeline, pk=pk)
    if not notif.dibaca:
        notif.dibaca = True
        notif.save(update_fields=['dibaca'])
    return redirect('extraction:pipeline')


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def run_pipeline_view(request):
    """
    POST /ekstraksi/jalankan/ — luncurkan ekstraksi + clustering di background (subprocess).

    Langsung mengembalikan redirect 302 (<1 dtk) agar tidak pernah terkena batas timeout
    Cloudflare (~100 dtk) atau Gunicorn (120 dtk). Lock lintas-worker dijaga lewat tabel JobPipeline.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    opsi = job_pipeline.normalisasi_opsi_pipeline(request.POST)
    job, sudah_berjalan = job_pipeline.mulai_job(user=request.user, opsi=opsi)
    if sudah_berjalan:
        messages.warning(
            request,
            'Pipeline ekstraksi sedang berjalan di latar belakang; pantau progres di bawah.',
        )
    elif job.status == JobPipeline.Status.GAGAL:
        messages.error(request, f'Proses ekstraksi gagal dimulai: {job.pesan_error}')
    elif opsi.get('tarik_ulasan'):
        messages.info(
            request,
            'Scraping Play Store, ekstraksi, dan clustering berjalan di latar belakang. '
            'Halaman akan diperbarui otomatis saat selesai.',
        )
    else:
        messages.info(
            request,
            'Proses ekstraksi berjalan di latar belakang. Halaman akan diperbarui otomatis saat selesai.',
        )

    return redirect('extraction:pipeline')


@role_required(*ROLE_MONITOR)
def pipeline_status_view(request):
    """
    GET /ekstraksi/status/ — endpoint polling HTMX (atau ?format=json) untuk progres JobPipeline.
    Mengirim header `HX-Refresh: true` tepat saat job yang sedang dipantau selesai/gagal.
    """
    aktif = job_pipeline.job_aktif()
    pantau_raw = (request.GET.get('pantau') or '').strip()
    job_dipantau = None
    if pantau_raw.isascii() and pantau_raw.isdigit():
        pantau_pk = int(pantau_raw)
        if 1 <= pantau_pk <= (1 << 63) - 1:
            job_dipantau = JobPipeline.objects.filter(pk=pantau_pk).select_related('dipicu_oleh').first()

    job_tampil = aktif or job_dipantau or job_pipeline.job_terakhir_baru()

    wants_json = (
        request.GET.get('format') == 'json'
        or 'application/json' in (request.headers.get('Accept') or '')
    )
    if wants_json:
        if job_tampil is None:
            return JsonResponse({'status': 'IDLE', 'tahap': None, 'selesai': True})
        return JsonResponse({
            'id': job_tampil.pk,
            'status': job_tampil.status,
            'tahap': job_tampil.tahap,
            'tahap_label': job_tampil.get_tahap_display(),
            'selesai': job_tampil.status != JobPipeline.Status.BERJALAN,
            'ringkasan': job_tampil.ringkasan,
            'peringatan': job_tampil.peringatan,
            'pesan_error': job_tampil.pesan_error,
        })

    response = render(request, 'extraction/partials/_pipeline_status.html', {
        'job_aktif': aktif,
        'job_terakhir': None if aktif else job_tampil,
    })
    if (
        request.headers.get('HX-Request')
        and job_dipantau is not None
        and job_dipantau.status != JobPipeline.Status.BERJALAN
    ):
        response['HX-Refresh'] = 'true'
    return response


@role_required(*ROLE_MONITOR)
def cluster_list_view(request):
    """Daftar cluster untuk pemantauan RE/Analyst."""
    status = request.GET.get('status', '').strip()
    jenis = request.GET.get('jenis', '').strip().upper()
    selected_app = request.GET.get('aplikasi', '').strip()
    clusters_qs = (
        Cluster.objects
        .select_related('aplikasi', 'representatif__ulasan__aplikasi', 'user_story')
        .prefetch_related('anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        .order_by('-jumlah_anggota', '-id')  # cluster terbesar dulu; cluster 1 anggota di halaman belakang
    )
    if selected_app:
        clusters_qs = clusters_qs.untuk_aplikasi(selected_app)
    if status in dict(Cluster.StatusCluster.choices):
        clusters_qs = clusters_qs.filter(status_cluster=status)
    else:
        status = ''
    ukuran = request.GET.get('ukuran', '').strip()
    if ukuran in ('2', '5', '10'):
        clusters_qs = clusters_qs.filter(jumlah_anggota__gte=int(ukuran))
    else:
        ukuran = ''
    if jenis in dict(JENIS_CLUSTER_CHOICES):
        clusters_qs = clusters_qs.dengan_jenis(jenis)
    else:
        jenis = ''

    paginator = Paginator(clusters_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'extraction/cluster_list.html', {
        'page_obj': page_obj,
        'apps': Aplikasi.objects.filter(aktif=True).order_by('nama_aplikasi'),
        'selected_app': selected_app,
        'status_choices': Cluster.StatusCluster.choices,
        'selected_status': status,
        'selected_jenis': jenis,
        'selected_ukuran': ukuran,
        'jenis_choices': JENIS_CLUSTER_CHOICES,
    })


@role_required(*ROLE_MONITOR)
def cluster_detail_view(request, pk):
    """
    Detail cluster beserta seluruh komentar asli dan elemen WHO/WHAT/WHY.

    RE melihat read-only. Analyst dapat menyetujui/menolak cluster yang masih
    menunggu validasi.
    """
    cluster = get_object_or_404(
        Cluster.objects.select_related('aplikasi', 'representatif__ulasan__aplikasi').prefetch_related(
            Prefetch(
                'anggota_set',
                queryset=ClusterAnggota.objects.select_related(
                    'hasil_ekstraksi__ulasan__aplikasi'
                ).order_by('id'),
            )
        ),
        pk=pk,
    )
    acting_role = _get_acting_role(request)

    anggota = list(cluster.anggota_set.all())
    story = UserStory.objects.filter(cluster=cluster).first()

    return render(request, 'extraction/cluster_detail.html', {
        'cluster': cluster,
        'anggota': anggota,
        'story': story,
        'can_validate': (
            acting_role == User.RolePengguna.ANALYST
            and cluster.status_cluster == Cluster.StatusCluster.MENUNGGU_VALIDASI
        ),
        'can_compose': (
            acting_role == User.RolePengguna.REQUIREMENTS_ENGINEER
            and cluster.status_cluster == Cluster.StatusCluster.TERVALIDASI
            and story is None
        ),
    })


@role_required(User.RolePengguna.ANALYST)
def validasi_list_view(request):
    """
    Halaman /validasi-ekstraksi/ (FR-VAL-01).

    Daftar cluster yang berstatus MENUNGGU_VALIDASI untuk divalidasi Analyst.
    Requirements Engineer dapat melihat komentar/cluster lewat halaman
    clustering, tetapi tidak lewat antarmuka validasi ini.
    """
    clusters = (
        Cluster.objects
        .filter(status_cluster=Cluster.StatusCluster.MENUNGGU_VALIDASI)
        .select_related('aplikasi', 'representatif__ulasan__aplikasi')
        .prefetch_related('anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        .order_by('-tanggal_dibuat')
    )

    return render(request, 'extraction/validasi.html', {
        'clusters': clusters,
    })


@role_required(User.RolePengguna.ANALYST)
def setujui_cluster_view(request, pk):
    """POST /validasi-ekstraksi/<pk>/setujui/ (FR-VAL-03)."""
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    cluster = get_object_or_404(Cluster, pk=pk)
    user = request.user if getattr(request.user, 'is_authenticated', False) else None

    try:
        validation.setujui_cluster(cluster, validator_user=user)
        messages.success(
            request,
            f"Cluster '{cluster.nama_topik}' berhasil tervalidasi.",
        )
    except validation.ValidationError as exc:
        messages.error(request, str(exc))

    if request.headers.get('HX-Request'):
        response = HttpResponse(status=200)
        response['HX-Redirect'] = '/validasi-ekstraksi/'
        return response

    return redirect('extraction:validasi_list')


@role_required(User.RolePengguna.ANALYST)
def tolak_cluster_view(request, pk):
    """POST /validasi-ekstraksi/<pk>/tolak/ (FR-VAL-04)."""
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    cluster = get_object_or_404(Cluster, pk=pk)
    user = request.user if getattr(request.user, 'is_authenticated', False) else None

    try:
        validation.tolak_cluster(cluster, validator_user=user)
        messages.info(
            request,
            f"Cluster '{cluster.nama_topik}' ditolak dan ditandai dihapus.",
        )
    except validation.ValidationError as exc:
        messages.error(request, str(exc))

    if request.headers.get('HX-Request'):
        response = HttpResponse(status=200)
        response['HX-Redirect'] = '/validasi-ekstraksi/'
        return response

    return redirect('extraction:validasi_list')


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def bandingkan_model_view(request):
    """GET: form. POST: ambil sampel ulasan acak (LOLOS), jalankan model terpilih, tampilkan berdampingan."""
    konteks = {
        'maks': BATAS_SAMPEL_BANDING,
        'aplikasi_list': Aplikasi.objects.order_by('nama_aplikasi'),
        'modelnya': MODEL_BANDING,
        'pilih_seed': 42,
        'hasil': None,
    }
    status_http = 200
    if request.method == 'POST':
        n, seed, pilihan, pkg = perbandingan.parse_parameter_banding(request.POST)
        konteks.update({'pilih_app': pkg, 'pilih_n': n, 'pilih_seed': seed, 'pilih_model': pilihan})
        if not perbandingan.cek_batas_laju_banding(getattr(request.user, 'pk', None)):
            messages.error(request, 'Terlalu banyak permintaan perbandingan model. Coba lagi dalam satu menit.')
            status_http = 429
        else:
            qs = Ulasan.objects.filter(status_filter=Ulasan.StatusFilter.LOLOS).select_related('aplikasi')
            if pkg:
                qs = qs.filter(aplikasi__package_name=pkg)
            hasil = perbandingan.bandingkan_model_ulasan(
                qs, jumlah=n, seed=seed, pilihan=pilihan, get_ekstraktor_fn=registry.get_ekstraktor,
            )
            if hasil is None:
                messages.warning(request, 'Tidak ada ulasan yang lolos filter untuk dibandingkan.')
            else:
                konteks['hasil'] = hasil
    return render(request, 'extraction/bandingkan_model.html', konteks, status=status_http)
