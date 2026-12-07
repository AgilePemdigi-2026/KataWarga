"""Model Aplikasi dan Ulasan (§5)."""
from django.db import models


class Aplikasi(models.Model):
    nama_aplikasi = models.CharField(max_length=100)
    package_name = models.CharField(max_length=150, unique=True)
    kategori = models.CharField(max_length=100, blank=True, default='')
    aktif = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Aplikasi'
        verbose_name_plural = 'Aplikasi'

    def __str__(self):
        return self.nama_aplikasi


class Ulasan(models.Model):
    class StatusFilter(models.TextChoices):
        LOLOS = 'LOLOS', 'Lolos'
        DIBUANG = 'DIBUANG', 'Dibuang'

    class AlasanFilter(models.TextChoices):
        PENDEK = 'terlalu pendek', 'Terlalu pendek'
        SPAM = 'spam', 'Spam'
        GENERIK = 'generik', 'Pujian/generik'
        TIDAK_RELEVAN = 'tidak relevan', 'Tidak relevan'
        DUPLIKAT = 'duplikat', 'Duplikat'
        TANPA_KEBUTUHAN = 'tanpa kebutuhan', 'Tanpa kebutuhan terdeteksi'

    aplikasi = models.ForeignKey(Aplikasi, on_delete=models.CASCADE, related_name='ulasan_set')
    # ID ulasan dari Play Store (reviewId). Kunci pencegah duplikat (FR-EKS-04);
    # kosong (NULL) untuk data dummy/unggahan CSV. # USULAN: kolom tambahan di luar ERD SRS
    review_id = models.CharField(max_length=100, null=True, blank=True, default=None)
    username_reviewer = models.CharField(max_length=150, blank=True, default='')
    isi_ulasan = models.TextField()
    tanggal_ulasan = models.DateField()
    skor_bintang = models.PositiveSmallIntegerField()
    status_filter = models.CharField(max_length=20, choices=StatusFilter.choices, default=StatusFilter.LOLOS)
    # Alasan ulasan dibuang (kosong bila LOLOS). Dicatat agar setiap pembuangan dapat dijelaskan.
    alasan_filter = models.CharField(max_length=30, choices=AlasanFilter.choices, blank=True, default='')
    tanggal_scraping = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ulasan'
        verbose_name_plural = 'Ulasan'
        constraints = [
            models.UniqueConstraint(
                fields=['aplikasi', 'review_id'],
                condition=models.Q(review_id__isnull=False),
                name='uniq_ulasan_aplikasi_review_id',
            ),
        ]

    def __str__(self):
        return f"Ulasan {self.aplikasi} - {self.skor_bintang}★"


class RiwayatScraping(models.Model):
    """Riwayat penarikan ulasan per aplikasi beserta checkpoint sukses terakhir (Issue #55 / KW-09)."""

    class Status(models.TextChoices):
        BERHASIL = 'BERHASIL', 'Berhasil'
        PARSIAL = 'PARSIAL', 'Parsial'
        GAGAL = 'GAGAL', 'Gagal'

    class Kebijakan(models.TextChoices):
        ATOMIC = 'ATOMIC', 'Atomic per aplikasi'
        CHECKPOINT = 'CHECKPOINT', 'Checkpoint parsial'

    aplikasi = models.ForeignKey(
        Aplikasi,
        on_delete=models.CASCADE,
        related_name='riwayat_scraping_set',
    )
    status = models.CharField(max_length=15, choices=Status.choices)
    kebijakan = models.CharField(max_length=15, choices=Kebijakan.choices, default=Kebijakan.ATOMIC)
    jumlah_diterima = models.PositiveIntegerField(default=0)
    jumlah_baru = models.PositiveIntegerField(default=0)
    jumlah_duplikat = models.PositiveIntegerField(default=0)
    jumlah_lolos = models.PositiveIntegerField(default=0)
    jumlah_dibuang = models.PositiveIntegerField(default=0)
    last_success_checkpoint = models.CharField(max_length=150, blank=True, default='')
    pesan_error = models.TextField(blank=True, default='')
    mulai_pada = models.DateTimeField(auto_now_add=True)
    selesai_pada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Riwayat Scraping'
        verbose_name_plural = 'Riwayat Scraping'
        ordering = ['-mulai_pada', '-id']

    def __str__(self):
        return f"Scraping {self.aplikasi} [{self.status}]"
