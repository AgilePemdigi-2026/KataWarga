"""Perhitungan metrik ringkas untuk Dashboard Overview."""
from datetime import date, datetime, time, timedelta
import math

from django.conf import settings
from django.db.models import Avg, Count, DateField, Max, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.utils import timezone

from backlog.models import BacklogItem
from extraction.models import Cluster, HasilEkstraksi
from reviews.models import Aplikasi, Ulasan
from reviews.services.aplikasi import normalisasi_nama_aplikasi
from stories.models import UserStory


NAMA_BULAN = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)

VALID_CHART_RANGES = ("7D", "1M", "6M", "1Y")
DEFAULT_CHART_RANGE = "6M"

_PERIOD_CONFIG = {
    "7D": ("daily", 7, "7 hari terakhir"),
    "1M": ("daily", 30, "30 hari terakhir"),
    "6M": ("monthly", 6, "enam bulan terakhir"),
    "1Y": ("monthly", 12, "satu tahun terakhir"),
}


def _persen(nilai, total):
    if not total:
        return 0.0
    return round((nilai / total) * 100, 1)


def _bulan_terakhir(jumlah=6, hari_ini=None):
    """Kembalikan ``jumlah`` bulan terakhir (termasuk bulan berjalan) secara kronologis."""
    if hari_ini is None:
        hari_ini = timezone.localdate()
    bulan = []
    tahun, nomor_bulan = hari_ini.year, hari_ini.month

    for _ in range(jumlah):
        bulan.append((tahun, nomor_bulan))
        nomor_bulan -= 1
        if nomor_bulan == 0:
            nomor_bulan = 12
            tahun -= 1

    return list(reversed(bulan))


def _local_datetime_bounds(start_date, end_date):
    """Bangun batas [start_dt, end_dt) lokal untuk query DateTimeField."""
    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date, time.min)
    if settings.USE_TZ:
        tz = timezone.get_current_timezone()
        return timezone.make_aware(start_dt, tz), timezone.make_aware(end_dt, tz), tz
    return start_dt, end_dt, None


def _normalize_bucket_key(bucket, is_daily):
    """Samakan tipe kunci bucket antar driver DB (SQLite & PostgreSQL)."""
    if bucket is None:
        return None
    if isinstance(bucket, datetime):
        bucket = bucket.date()
    return bucket if is_daily else (bucket.year, bucket.month)


def data_tren_periode(range_key=DEFAULT_CHART_RANGE):
    """Hitung tren rata-rata rating ulasan dan User Story dibuat per periode."""
    if isinstance(range_key, str):
        key = range_key.strip().upper()
    elif range_key is None:
        key = ""
    else:
        key = str(range_key).strip().upper()

    if key not in VALID_CHART_RANGES:
        raise ValueError(f"Rentang grafik tidak valid: {range_key!r}")

    granularity, bucket_count, period_label = _PERIOD_CONFIG[key]
    hari_ini = timezone.localdate()
    is_daily = granularity == "daily"

    if is_daily:
        start_date = hari_ini - timedelta(days=bucket_count - 1)
        end_date = hari_ini + timedelta(days=1)
        bucket_keys = [start_date + timedelta(days=offset) for offset in range(bucket_count)]
        labels = [f"{d.day} {NAMA_BULAN[d.month - 1]}" for d in bucket_keys]
        tooltip_labels = [
            f"{d.day} {NAMA_BULAN[d.month - 1]} {d.year}" for d in bucket_keys
        ]
    else:
        bucket_keys = _bulan_terakhir(bucket_count, hari_ini=hari_ini)
        start_year, start_month = bucket_keys[0]
        start_date = date(start_year, start_month, 1)
        end_date = (
            date(hari_ini.year + 1, 1, 1)
            if hari_ini.month == 12
            else date(hari_ini.year, hari_ini.month + 1, 1)
        )
        labels = [NAMA_BULAN[bulan - 1] for _, bulan in bucket_keys]
        tooltip_labels = [f"{NAMA_BULAN[bulan - 1]} {tahun}" for tahun, bulan in bucket_keys]

    ulasan_qs = Ulasan.objects.filter(
        tanggal_ulasan__gte=start_date,
        tanggal_ulasan__lt=end_date,
        skor_bintang__gte=1,
        skor_bintang__lte=5,
    )

    if is_daily:
        bucket_field = "tanggal_ulasan"
        sentiment_rows = (
            ulasan_qs.values("tanggal_ulasan")
            .annotate(rata=Avg("skor_bintang"))
            .order_by()
        )
    else:
        bucket_field = "bucket"
        sentiment_rows = (
            ulasan_qs.annotate(bucket=TruncMonth("tanggal_ulasan"))
            .values("bucket")
            .annotate(rata=Avg("skor_bintang"))
            .order_by()
        )

    sentiment_map = {}
    for row in sentiment_rows:
        b_key = _normalize_bucket_key(row[bucket_field], is_daily=is_daily)
        if b_key is not None and row["rata"] is not None:
            sentiment_map[b_key] = round(float(row["rata"]), 2)

    overall_rata = ulasan_qs.aggregate(rata=Avg("skor_bintang"))["rata"]
    avg_rating = round(float(overall_rata), 1) if overall_rata is not None else None

    start_dt, end_dt, tz = _local_datetime_bounds(start_date, end_date)
    story_trunc = (
        TruncDate("tanggal_disusun", tzinfo=tz)
        if is_daily
        else TruncMonth("tanggal_disusun", output_field=DateField(), tzinfo=tz)
    )
    # .order_by() mencegah Meta.ordering UserStory ikut masuk ke GROUP BY.
    story_rows = (
        UserStory.objects.filter(
            tanggal_disusun__gte=start_dt,
            tanggal_disusun__lt=end_dt,
        )
        .annotate(bucket=story_trunc)
        .values("bucket")
        .annotate(jumlah=Count("id"))
        .order_by()
    )

    story_map = {}
    for row in story_rows:
        b_key = _normalize_bucket_key(row["bucket"], is_daily=is_daily)
        if b_key is not None:
            story_map[b_key] = int(row["jumlah"])

    sentiment = [sentiment_map.get(b_key, None) for b_key in bucket_keys]
    stories = [story_map.get(b_key, 0) for b_key in bucket_keys]
    max_stories = max(5, math.ceil(max(stories or [0]) / 5) * 5)
    has_data = any(v is not None for v in sentiment) or any(v > 0 for v in stories)
    empty_message = f"Belum ada ulasan bertanggal atau User Story pada {period_label}."

    return {
        "range": key,
        "period_label": period_label,
        "empty_message": empty_message,
        "labels": labels,
        "tooltip_labels": tooltip_labels,
        "sentiment": sentiment,
        "stories": stories,
        "avg_rating": avg_rating,
        "max_stories": max_stories,
        "has_data": has_data,
    }


def build_sentiment_chart_data(tren):
    """Bangun payload JSON datar grafik untuk template overview dan API JSON."""
    return {
        "range": tren["range"],
        "valid_ranges": list(VALID_CHART_RANGES),
        "period_label": tren["period_label"],
        "empty_message": tren["empty_message"],
        "labels": tren["labels"],
        "tooltip_labels": tren["tooltip_labels"],
        "avg_rating": tren["avg_rating"],
        "max_stories": tren["max_stories"],
        "has_data": tren["has_data"],
        "series": [
            {
                "key": "sentiment",
                "name": "Rata-rata sentimen",
                "values": tren["sentiment"],
                "max": 5,
                "color": "var(--kw-chart-sentiment)",
                "unit": "dari 5",
            },
            {
                "key": "stories",
                "name": "User Story dibuat",
                "values": tren["stories"],
                "max": tren["max_stories"],
                "color": "var(--kw-chart-story)",
                "unit": "story",
            },
        ],
        "aria_label": (
            f"Grafik {tren['period_label']}: rata-rata rating ulasan dan "
            "jumlah user story yang dibuat"
        ),
    }


def _data_tren_bulanan():
    """Wrapper kompatibilitas untuk tren enam bulan terakhir."""
    return data_tren_periode(DEFAULT_CHART_RANGE)


def _distribusi_rating():
    """Distribusi bintang 1–5 per aplikasi dengan satu query agregat."""
    rows = (
        Ulasan.objects
        .filter(skor_bintang__gte=1, skor_bintang__lte=5)
        .values("aplikasi_id", "skor_bintang")
        .annotate(jumlah=Count("id"))
    )
    hasil = {}
    for row in rows:
        app_id = row["aplikasi_id"]
        bintang = int(row["skor_bintang"])
        hasil[(app_id, bintang)] = row["jumlah"]
    return hasil


def ringkasan_dashboard():
    total_ulasan = Ulasan.objects.count()
    ulasan_dibuang = Ulasan.objects.filter(
        status_filter=Ulasan.StatusFilter.DIBUANG
    ).count()
    total_ekstraksi = HasilEkstraksi.objects.count()

    rata_confidence = (
        HasilEkstraksi.objects.aggregate(rata=Avg("skor_confidence"))["rata"]
        or 0
    )

    status_cluster = {
        row["status_cluster"]: row["jumlah"]
        for row in Cluster.objects.values("status_cluster").annotate(
            jumlah=Count("id")
        )
    }
    status_story = {
        row["status_persetujuan"]: row["jumlah"]
        for row in UserStory.objects.values("status_persetujuan").annotate(
            jumlah=Count("id")
        )
    }
    status_backlog = {
        row["status_eksekusi"]: row["jumlah"]
        for row in BacklogItem.objects.values("status_eksekusi").annotate(
            jumlah=Count("id")
        )
    }

    top_clusters = list(
        Cluster.objects.order_by("-jumlah_anggota", "-tanggal_dibuat")[:5]
    )

    aplikasi_semua = list(
        Aplikasi.objects.filter(aktif=True).annotate(
            rata_rating=Avg(
                "ulasan_set__skor_bintang",
                filter=Q(ulasan_set__skor_bintang__gte=1, ulasan_set__skor_bintang__lte=5),
            ),
            jumlah_ulasan=Count("ulasan_set"),
        ).order_by("nama_aplikasi", "-jumlah_ulasan", "id")
    )
    # Sembunyikan duplikat kosong (0 ulasan) bila sudah ada aplikasi aktif bernama sama yang memiliki ulasan
    nama_berisi = {
        normalisasi_nama_aplikasi(app.nama_aplikasi)
        for app in aplikasi_semua
        if app.jumlah_ulasan > 0
    }
    aplikasi = [
        app for app in aplikasi_semua
        if app.jumlah_ulasan > 0 or normalisasi_nama_aplikasi(app.nama_aplikasi) not in nama_berisi
    ]

    distribusi = _distribusi_rating()
    for app in aplikasi:
        # Rata-rata rating konsisten dengan ulasan valid 1-5 (atau 0.0 jika belum ada rating valid)
        app.rata_rating = round(float(app.rata_rating), 1) if app.rata_rating is not None else 0.0

        # Hitung total ulasan dengan rating valid untuk denominator yang akurat
        bintang_counts = [distribusi.get((app.pk, b), 0) for b in range(1, 6)]
        total_berating = sum(bintang_counts)
        denominator = total_berating if total_berating > 0 else 0

        rincian = []
        for bintang in range(5, 0, -1):
            jumlah = distribusi.get((app.pk, bintang), 0)
            persen = _persen(jumlah, denominator) if denominator > 0 else 0.0
            rincian.append({
                "bintang": bintang,
                "jumlah": jumlah,
                "persen": persen,
                "persen_css": f"{persen:.1f}",
            })
        app.distribusi_bintang = rincian

    ulasan_terakhir = Ulasan.objects.aggregate(
        terakhir=Max("tanggal_scraping")
    )["terakhir"]
    ekstraksi_terakhir = HasilEkstraksi.objects.aggregate(
        terakhir=Max("tanggal_ekstraksi")
    )["terakhir"]

    tren = data_tren_periode(DEFAULT_CHART_RANGE)

    return {
        "total_ulasan": total_ulasan,
        "ulasan_lolos": Ulasan.objects.filter(
            status_filter=Ulasan.StatusFilter.LOLOS
        ).count(),
        "ulasan_dibuang": ulasan_dibuang,
        "filtered_noise_rate": _persen(ulasan_dibuang, total_ulasan),
        "total_ekstraksi": total_ekstraksi,
        "total_cluster": Cluster.objects.count(),
        "cluster_menunggu_validasi": status_cluster.get(
            Cluster.StatusCluster.MENUNGGU_VALIDASI, 0
        ),
        "cluster_tervalidasi": status_cluster.get(
            Cluster.StatusCluster.TERVALIDASI, 0
        ),
        "total_user_story": UserStory.objects.count(),
        "story_menunggu": status_story.get(
            UserStory.StatusPersetujuan.MENUNGGU_PERSETUJUAN, 0
        ),
        "story_disetujui": status_story.get(
            UserStory.StatusPersetujuan.DISETUJUI, 0
        ),
        "story_diabaikan": status_story.get(
            UserStory.StatusPersetujuan.DIABAIKAN, 0
        ),
        "model_confidence_score": round(float(rata_confidence) * 100, 1),
        "backlog_total": BacklogItem.objects.count(),
        "backlog_siap": status_backlog.get(
            BacklogItem.StatusEksekusi.SIAP_DIEKSEKUSI, 0
        ),
        "backlog_dikerjakan": status_backlog.get(
            BacklogItem.StatusEksekusi.SEDANG_DIKERJAKAN, 0
        ),
        "backlog_selesai": status_backlog.get(
            BacklogItem.StatusEksekusi.SELESAI, 0
        ),
        "top_clusters": top_clusters,
        "aplikasi": aplikasi,
        "ulasan_terakhir": ulasan_terakhir,
        "ekstraksi_terakhir": ekstraksi_terakhir,
        "tren": tren,
        "chart_data": build_sentiment_chart_data(tren),
    }
