"""
Views untuk Extraction Pipeline, Clustering, dan Validasi Hasil Ekstraksi.

RBAC:
- Requirements Engineer: melihat/menjalankan pipeline dan memantau cluster.
- Analyst: melihat pipeline (read-only) dan memvalidasi cluster.
- Product Owner/Tim Developer: tidak memiliki akses ke area ini.
"""
from django.contrib import messages
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import _get_acting_role, role_required
from accounts.models import User
from extraction.models import Cluster, HasilEkstraksi
import random
import time

from extraction.services import registry, validation
from extraction.services.llm import LLMError
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory


# Filter jenis di daftar cluster: LAINNYA (bukan kebutuhan spesifik) tidak di-cluster, jadi tidak ditawarkan.
JENIS_CLUSTER_CHOICES = [(k, v) for k, v in HasilEkstraksi.JenisKebutuhan.choices if k != 'LAINNYA']

ROLE_MONITOR = (
    User.RolePengguna.REQUIREMENTS_ENGINEER,
    User.RolePengguna.ANALYST,
)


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
    if selected_jenis in dict(HasilEkstraksi.JenisKebutuhan.choices):
        ulasan_qs = ulasan_qs.filter(hasil_ekstraksi_set__jenis_kebutuhan=selected_jenis).distinct()
    else:
        selected_jenis = ''
    if query:
        ulasan_qs = ulasan_qs.filter(isi_ulasan__icontains=query)

    paginator = Paginator(ulasan_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    clusters = (
        Cluster.objects
        .prefetch_related('anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        .order_by('-jumlah_anggota', '-id')[:8]
    )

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
        'can_run': acting_role == User.RolePengguna.REQUIREMENTS_ENGINEER,
    })


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def run_pipeline_view(request):
    """
    POST /ekstraksi/jalankan/ — jalankan ekstraksi + clustering yang tersedia.

    Scraping tetap dijalankan melalui management command/jadwal karena
    membutuhkan akses jaringan. Aksi ini memproses ulasan yang sudah tersimpan.
    """
    if request.method != 'POST':
        return HttpResponseForbidden('Metode tidak diizinkan.')

    try:
        call_command('extract_reviews')
        try:
            call_command('klasifikasi_jenis')  # gagal di sini tidak boleh menggagalkan clustering
        except Exception:  # noqa: BLE001
            messages.warning(request, 'Klasifikasi jenis (bug/fitur) belum selesai; dapat dijalankan ulang nanti.')
        call_command('cluster_reviews')
        try:
            call_command('namai_cluster')  # nama topik oleh LLM; bila gagal, nama heuristik tetap dipakai
        except Exception:  # noqa: BLE001
            messages.warning(request, 'Penamaan cluster oleh LLM belum selesai; dapat dijalankan ulang nanti.')
    except CommandError as exc:
        messages.error(request, f'Proses ekstraksi gagal: {exc}')
    except Exception as exc:  # jangan bocorkan traceback ke pengguna
        messages.error(
            request,
            f'Proses ekstraksi gagal dijalankan: {type(exc).__name__}.',
        )
    else:
        messages.success(request, 'Proses ekstraksi selesai')

    return redirect('extraction:pipeline')


@role_required(*ROLE_MONITOR)
def cluster_list_view(request):
    """Daftar cluster untuk pemantauan RE/Analyst."""
    status = request.GET.get('status', '').strip()
    jenis = request.GET.get('jenis', '').strip().upper()
    clusters_qs = (
        Cluster.objects
        .prefetch_related('anggota_set__hasil_ekstraksi__ulasan__aplikasi')
        .order_by('-jumlah_anggota', '-id')  # cluster terbesar dulu; cluster 1 anggota di halaman belakang
    )
    if status in dict(Cluster.StatusCluster.choices):
        clusters_qs = clusters_qs.filter(status_cluster=status)
    ukuran = request.GET.get('ukuran', '').strip()
    if ukuran in ('2', '5', '10'):
        clusters_qs = clusters_qs.filter(jumlah_anggota__gte=int(ukuran))
    else:
        ukuran = ''
    if jenis in dict(JENIS_CLUSTER_CHOICES):
        # "mengandung": cluster campuran muncul di kedua filter, supaya tidak ada kebutuhan yang tersembunyi.
        # Satu filter() = satu join yang sama, jadi anggota DIHAPUS tidak ikut dihitung.
        clusters_qs = clusters_qs.filter(
            anggota_set__hasil_ekstraksi__jenis_kebutuhan=jenis,
            anggota_set__hasil_ekstraksi__status_validasi__in=[
                HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI, HasilEkstraksi.StatusValidasi.TERVALIDASI],
        ).distinct()
    else:
        jenis = ''

    paginator = Paginator(clusters_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'extraction/cluster_list.html', {
        'page_obj': page_obj,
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
        Cluster.objects.prefetch_related(
            'anggota_set__hasil_ekstraksi__ulasan__aplikasi'
        ),
        pk=pk,
    )
    acting_role = _get_acting_role(request)

    anggota = list(
        cluster.anggota_set
        .select_related('hasil_ekstraksi__ulasan__aplikasi')
        .order_by('id')
    )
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


# ---------------------------------------------------------------------------
# Perbandingan model (Gemini vs LLM kampus) — langsung di UI, tanpa menulis ke basis data
# ---------------------------------------------------------------------------

MODEL_BANDING = ('gemini', 'kampus')
BATAS_SAMPEL_BANDING = 8  # jaga total waktu di bawah batas proxy (Cloudflare ~100 dtk) dan gunicorn (120 dtk)


def _jalankan_model(nama, teks_list):
    """Jalankan satu ekstraktor atas daftar teks. Mengembalikan dict hasil/galat; tidak menulis ke DB."""
    try:
        ekstraktor = registry.get_ekstraktor(nama)
    except (LLMError, ValueError) as exc:
        return {'nama': nama, 'galat': f'{type(exc).__name__}: {exc}', 'baris': None, 'detik': 0, 'model': ''}
    t0 = time.monotonic()
    try:
        hasil = ekstraktor.ekstrak_batch(teks_list)
    except Exception as exc:  # noqa: BLE001
        return {'nama': nama, 'galat': f'{type(exc).__name__}: {exc}', 'baris': None,
                'detik': round(time.monotonic() - t0, 1), 'model': ekstraktor.model}
    baris = []
    for h in hasil:
        baris.append({'galat': f'{type(h).__name__}: {h}'} if isinstance(h, Exception) else {'objek': list(h)})
    return {'nama': nama, 'galat': '', 'baris': baris, 'detik': round(time.monotonic() - t0, 1),
            'model': ekstraktor.model, 'jumlah': sum(len(b.get('objek', [])) for b in baris),
            'why': sum(1 for b in baris for o in b.get('objek', []) if o.why)}


@role_required(User.RolePengguna.REQUIREMENTS_ENGINEER)
def bandingkan_model_view(request):
    """GET: form. POST: ambil sampel ulasan acak (LOLOS), jalankan Gemini dan LLM kampus, tampilkan berdampingan."""
    konteks = {'maks': BATAS_SAMPEL_BANDING, 'aplikasi_list': Aplikasi.objects.order_by('nama_aplikasi'),
               'modelnya': MODEL_BANDING, 'hasil': None}
    if request.method == 'POST':
        try:
            n = max(1, min(int(request.POST.get('jumlah', 5)), BATAS_SAMPEL_BANDING))
            seed = int(request.POST.get('seed') or 42)
        except ValueError:
            n, seed = 5, 42
        pilihan = [m for m in request.POST.getlist('model') if m in MODEL_BANDING] or list(MODEL_BANDING)
        qs = Ulasan.objects.filter(status_filter=Ulasan.StatusFilter.LOLOS).select_related('aplikasi')
        pkg = request.POST.get('aplikasi', '').strip()
        if pkg:
            qs = qs.filter(aplikasi__package_name=pkg)
        ids = sorted(qs.values_list('id', flat=True))
        terpilih = random.Random(seed).sample(ids, min(n, len(ids)))
        ulasan = list(qs.filter(id__in=terpilih).order_by('id'))
        if not ulasan:
            messages.warning(request, 'Tidak ada ulasan yang lolos filter untuk dibandingkan.')
        else:
            teks = [u.isi_ulasan for u in ulasan]
            per_model = [_jalankan_model(m, teks) for m in pilihan]
            baris = []
            for i, u in enumerate(ulasan):
                baris.append({'ulasan': u, 'per_model': [
                    {'nama': r['nama'], 'galat': r['galat'], 'item': (r['baris'][i] if r['baris'] else None)}
                    for r in per_model]})
            konteks['hasil'] = {'ringkas': per_model, 'baris': baris, 'seed': seed, 'n': len(ulasan)}
        konteks.update({'pilih_app': pkg, 'pilih_n': n, 'pilih_seed': seed, 'pilih_model': pilihan})
    return render(request, 'extraction/bandingkan_model.html', konteks)
