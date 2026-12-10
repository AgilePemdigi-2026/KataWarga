"""Model HasilEkstraksi, Cluster, ClusterAnggota (§5)."""
from collections import Counter

from django.conf import settings
from django.db import models
from django.db.models import Q


class HasilEkstraksi(models.Model):
    class StatusValidasi(models.TextChoices):
        MENUNGGU_VALIDASI = 'MENUNGGU_VALIDASI', 'Menunggu Validasi'
        TERVALIDASI = 'TERVALIDASI', 'Tervalidasi'
        DIHAPUS = 'DIHAPUS', 'Dihapus'

    class JenisKebutuhan(models.TextChoices):
        BUG = 'BUG', 'Pelaporan Bug'
        FITUR = 'FITUR', 'Request Fitur'
        LAINNYA = 'LAINNYA', 'Bukan Kebutuhan Spesifik'  # pujian / permintaan terlalu umum; tidak di-cluster

    ulasan = models.ForeignKey('reviews.Ulasan', on_delete=models.CASCADE, related_name='hasil_ekstraksi_set')
    teks_who = models.CharField(max_length=100, blank=True, default='')
    teks_what = models.CharField(max_length=1000)
    teks_why = models.CharField(max_length=1000, blank=True, default='')
    skor_confidence = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    # Metadata ekstraksi LLM (Sprint 3 bagian C). Kosong untuk ekstraktor aturan.
    kalimat_user_story = models.TextField(blank=True, default='')  # "As a ..., I want to ..., so that ..."
    evidence = models.TextField(blank=True, default='')            # kutipan dari ulasan yang mendukung
    evidence_why = models.TextField(blank=True, default='')        # kutipan yang menjadi dasar WHY (kosong bila WHY kosong)
    sentimen = models.CharField(max_length=20, blank=True, default='')
    # Jenis kebutuhan (bug / fitur), diisi langkah klasifikasi LLM terpisah (perintah klasifikasi_jenis).
    # Kosong = belum diklasifikasi.
    jenis_kebutuhan = models.CharField(max_length=10, choices=JenisKebutuhan.choices, blank=True, default='',
                                       db_index=True)
    nama_ekstraktor = models.CharField(max_length=30, blank=True, default='')
    model_llm = models.CharField(max_length=60, blank=True, default='')
    versi_prompt = models.CharField(max_length=20, blank=True, default='')
    # Embedding teks WHAT (bagian D), disimpan agar tidak memanggil API berulang. L2-normalized.
    embedding_what = models.JSONField(null=True, blank=True, default=None)
    model_embedding = models.CharField(max_length=60, blank=True, default='')
    status_validasi = models.CharField(max_length=20, choices=StatusValidasi.choices, default=StatusValidasi.MENUNGGU_VALIDASI)
    pengguna = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='validasi_ekstraksi_set')
    tanggal_ekstraksi = models.DateTimeField(auto_now_add=True)
    tanggal_validasi = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Hasil Ekstraksi'
        verbose_name_plural = 'Hasil Ekstraksi'

    def __str__(self):
        return f"Ekstraksi #{self.pk}"


class GalatEkstraksi(models.Model):
    """Log kegagalan ekstraksi/verifikasi, agar tidak ada hasil yang hilang diam-diam."""
    ulasan = models.ForeignKey('reviews.Ulasan', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='galat_ekstraksi_set')
    nama_ekstraktor = models.CharField(max_length=30, blank=True, default='')
    versi_prompt = models.CharField(max_length=20, blank=True, default='')
    jenis = models.CharField(max_length=40)   # mis. LLMTimeoutError, evidence_tidak_ditemukan
    pesan = models.TextField(blank=True, default='')
    tanggal = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Galat Ekstraksi'
        verbose_name_plural = 'Galat Ekstraksi'

    def __str__(self):
        return f"{self.jenis} (ulasan {self.ulasan_id})"


class ClusterQuerySet(models.QuerySet):
    """QuerySet terpusat untuk filter domain Cluster agar views dan API tidak menyimpang."""

    def dengan_jenis(self, jenis):
        """
        Filter cluster yang MENGANDUNG minimal satu anggota aktif (bukan DIHAPUS) berjenis `jenis`.
        Satu .filter() memakai satu join sehingga kondisi jenis & status berlaku pada anggota yang sama.
        """
        return self.filter(
            anggota_set__hasil_ekstraksi__jenis_kebutuhan=jenis,
            anggota_set__hasil_ekstraksi__status_validasi__in=[
                HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI,
                HasilEkstraksi.StatusValidasi.TERVALIDASI,
            ],
        ).distinct()

    def untuk_aplikasi(self, package_name):
        """Filter cluster milik satu aplikasi (mendukung fallback cluster lama tanpa kolom aplikasi, kecualikan DIHAPUS)."""
        return self.filter(
            Q(aplikasi__package_name=package_name)
            | Q(
                aplikasi__isnull=True,
                anggota_set__hasil_ekstraksi__ulasan__aplikasi__package_name=package_name,
                anggota_set__hasil_ekstraksi__status_validasi__in=[
                    HasilEkstraksi.StatusValidasi.MENUNGGU_VALIDASI,
                    HasilEkstraksi.StatusValidasi.TERVALIDASI,
                ],
            )
        ).distinct()


class Cluster(models.Model):
    class StatusCluster(models.TextChoices):
        MENUNGGU_VALIDASI = 'MENUNGGU_VALIDASI', 'Menunggu Validasi'
        TERVALIDASI = 'TERVALIDASI', 'Tervalidasi'
        SIGNIFIKAN = 'SIGNIFIKAN', 'Signifikan'
        DIABAIKAN = 'DIABAIKAN', 'Diabaikan'

    JENIS_FILTER_CLUSTER = (
        HasilEkstraksi.JenisKebutuhan.BUG,
        HasilEkstraksi.JenisKebutuhan.FITUR,
    )

    aplikasi = models.ForeignKey(
        'reviews.Aplikasi',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cluster_set',
    )
    nama_topik = models.CharField(max_length=200)
    nama_topik_manual = models.BooleanField(
        default=False,
        help_text="Menandai apakah label nama topik diubah atau ditentukan secara manual oleh analis/admin.",
    )
    jumlah_anggota = models.PositiveIntegerField(default=0)
    skor_signifikansi = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    status_cluster = models.CharField(max_length=20, choices=StatusCluster.choices, default=StatusCluster.MENUNGGU_VALIDASI)
    tanggal_dibuat = models.DateTimeField(auto_now_add=True)
    # Bagian D: hasil ekstraksi yang paling mewakili cluster (terdekat ke centroid) + parameter pembentukan.
    representatif = models.ForeignKey('HasilEkstraksi', on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name='+')
    metode = models.CharField(max_length=20, blank=True, default='')
    ambang_jarak = models.FloatField(null=True, blank=True)
    rata_jarak = models.FloatField(null=True, blank=True)  # rata-rata jarak cosine antar-anggota (kohesi)

    objects = ClusterQuerySet.as_manager()

    class Meta:
        verbose_name = 'Cluster'
        verbose_name_plural = 'Cluster'

    def __str__(self):
        return f"Cluster: {self.nama_topik}"

    @property
    def aplikasi_efektif(self):
        """Kembalikan Aplikasi milik cluster ini (fallback ke representatif/anggota untuk data lama)."""
        if self.aplikasi_id:
            return self.aplikasi
        if self.representatif_id and self.representatif and self.representatif.ulasan_id:
            return self.representatif.ulasan.aplikasi
        for ca in self.anggota_set.all():
            he = ca.hasil_ekstraksi
            if he and he.status_validasi != HasilEkstraksi.StatusValidasi.DIHAPUS and he.ulasan_id:
                return he.ulasan.aplikasi
        return None

    def ringkasan_jenis(self):
        """
        Komposisi jenis kebutuhan anggota (yang tidak DIHAPUS). `dominan` = BUG/FITUR bila salah satunya
        >= 70% dari anggota yang sudah diklasifikasi, selain itu CAMPURAN; kosong bila belum ada yang diklasifikasi.
        Memakai prefetch `anggota_set__hasil_ekstraksi` bila tersedia (tanpa query tambahan).
        """
        jk = HasilEkstraksi.JenisKebutuhan
        hitung = Counter(
            ca.hasil_ekstraksi.jenis_kebutuhan for ca in self.anggota_set.all()
            if ca.hasil_ekstraksi.status_validasi != HasilEkstraksi.StatusValidasi.DIHAPUS)
        bug = hitung[jk.BUG]
        fitur = hitung[jk.FITUR]
        belum = hitung['']
        lainnya = hitung[jk.LAINNYA]
        n = bug + fitur
        if not n:
            dominan = ''
        elif bug / n >= 0.7:
            dominan = jk.BUG.value
        elif fitur / n >= 0.7:
            dominan = jk.FITUR.value
        else:
            dominan = 'CAMPURAN'
        return {
            'bug': bug,
            'fitur': fitur,
            'belum': belum,
            'lainnya': lainnya,
            'total': bug + fitur + belum + lainnya,
            'dominan': dominan,
            'persen_bug': round(100 * bug / n) if n else 0,
        }


class ClusterAnggota(models.Model):
    cluster = models.ForeignKey(Cluster, on_delete=models.CASCADE, related_name='anggota_set')
    hasil_ekstraksi = models.ForeignKey(HasilEkstraksi, on_delete=models.CASCADE, related_name='cluster_set')
    tanggal_cluster_anggota = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Anggota Cluster'
        verbose_name_plural = 'Anggota Cluster'
        unique_together = ('cluster', 'hasil_ekstraksi')

    def __str__(self):
        return f"Cluster {self.cluster_id} ← Ekstraksi {self.hasil_ekstraksi_id}"


class LogValidasi(models.Model):
    """Jejak audit tindakan analis: siapa, kapan, apa yang diubah (nilai lama -> baru)."""
    class Aksi(models.TextChoices):
        SETUJUI = 'SETUJUI', 'Setujui'
        TOLAK = 'TOLAK', 'Tolak'
        PERBAIKI = 'PERBAIKI', 'Perbaiki'

    class Objek(models.TextChoices):
        EKSTRAKSI = 'EKSTRAKSI', 'Hasil Ekstraksi'
        CLUSTER = 'CLUSTER', 'Cluster'

    objek_jenis = models.CharField(max_length=12, choices=Objek.choices)
    objek_id = models.PositiveIntegerField()
    aksi = models.CharField(max_length=10, choices=Aksi.choices)
    pengguna = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='log_validasi_set')
    nilai_lama = models.JSONField(null=True, blank=True)
    nilai_baru = models.JSONField(null=True, blank=True)
    catatan = models.CharField(max_length=500, blank=True, default='')
    tanggal = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Log Validasi'
        verbose_name_plural = 'Log Validasi'
        ordering = ['-tanggal', '-id']
        indexes = [models.Index(fields=['objek_jenis', 'objek_id'])]

    def __str__(self):
        return f"{self.aksi} {self.objek_jenis} #{self.objek_id}"


class NotifikasiPipeline(models.Model):
    """Notifikasi kegagalan/peringatan pipeline untuk Requirements Engineer (FR-EKS-12, Issue #23)."""

    class Tingkat(models.TextChoices):
        ERROR = 'ERROR', 'Galat'
        WARNING = 'WARNING', 'Peringatan'
        INFO = 'INFO', 'Informasi'

    class Tahap(models.TextChoices):
        SCRAPING = 'SCRAPING', 'Scraping'
        EKSTRAKSI = 'EKSTRAKSI', 'Ekstraksi'
        CLUSTERING = 'CLUSTERING', 'Clustering'
        PIPELINE = 'PIPELINE', 'Pipeline'

    tingkat = models.CharField(max_length=10, choices=Tingkat.choices, default=Tingkat.ERROR)
    tahap = models.CharField(max_length=15, choices=Tahap.choices, default=Tahap.PIPELINE)
    aplikasi = models.ForeignKey(
        'reviews.Aplikasi',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifikasi_pipeline_set',
    )
    judul = models.CharField(max_length=200)
    pesan = models.TextField(blank=True, default='')
    dibaca = models.BooleanField(default=False)
    dibuat_pada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notifikasi Pipeline'
        verbose_name_plural = 'Notifikasi Pipeline'
        ordering = ['-dibuat_pada', '-id']

    def __str__(self):
        return f"[{self.tingkat}/{self.tahap}] {self.judul}"


class JobPipeline(models.Model):
    """Status & lock lintas-worker untuk eksekusi background tombol 'Jalankan Ekstraksi'."""

    class Status(models.TextChoices):
        BERJALAN = 'BERJALAN', 'Sedang berjalan'
        SELESAI = 'SELESAI', 'Selesai'
        GAGAL = 'GAGAL', 'Gagal'

    class Tahap(models.TextChoices):
        ANTRIAN = 'ANTRIAN', 'Menyiapkan proses'
        SCRAPING = 'SCRAPING', 'Scraping Play Store'
        EKSTRAKSI = 'EKSTRAKSI', 'Ekstraksi Who-What-Why'
        KLASIFIKASI = 'KLASIFIKASI', 'Klasifikasi jenis (Bug/Fitur)'
        CLUSTERING = 'CLUSTERING', 'Pengelompokan cluster'
        PENAMAAN = 'PENAMAAN', 'Penamaan topik cluster'
        SELESAI = 'SELESAI', 'Selesai'

    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.BERJALAN, db_index=True,
    )
    tahap = models.CharField(
        max_length=15, choices=Tahap.choices, default=Tahap.ANTRIAN,
    )
    dipicu_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='job_pipeline_set',
    )
    pid = models.PositiveIntegerField(null=True, blank=True)
    opsi = models.JSONField(default=dict, blank=True)
    ringkasan = models.TextField(blank=True, default='')
    peringatan = models.TextField(blank=True, default='')
    pesan_error = models.TextField(blank=True, default='')
    mulai_pada = models.DateTimeField(auto_now_add=True)
    diperbarui_pada = models.DateTimeField(auto_now=True)
    selesai_pada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Job Pipeline'
        verbose_name_plural = 'Job Pipeline'
        ordering = ['-mulai_pada', '-id']

    def __str__(self):
        return f"JobPipeline #{self.pk} [{self.status} · {self.tahap}]"
