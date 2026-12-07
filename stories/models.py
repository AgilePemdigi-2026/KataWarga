"""Model UserStory dan riwayat suntingannya (§5, FR-APP-06)."""
from django.conf import settings
from django.db import models


def _format_kalimat(peran, kebutuhan, alasan=''):
    kalimat = f"Sebagai {peran}, saya ingin {kebutuhan}"
    if alasan:
        kalimat += f", supaya {alasan}"
    return kalimat


class UserStory(models.Model):
    class StatusPersetujuan(models.TextChoices):
        MENUNGGU_PERSETUJUAN = 'MENUNGGU_PERSETUJUAN', 'Menunggu Persetujuan'
        DISETUJUI = 'DISETUJUI', 'Disetujui'
        DIABAIKAN = 'DIABAIKAN', 'Diabaikan'

    class LevelPrioritas(models.TextChoices):
        TINGGI = 'TINGGI', 'Tinggi'
        SEDANG = 'SEDANG', 'Sedang'
        RENDAH = 'RENDAH', 'Rendah'

    cluster = models.OneToOneField(
        'extraction.Cluster', on_delete=models.CASCADE, related_name='user_story',
    )
    peran = models.CharField(max_length=200)
    kebutuhan = models.CharField(max_length=1000)
    alasan = models.CharField(max_length=1000, blank=True, default='')

    # Snapshot versi asli hasil AI (FR-APP-06) agar perubahan RE/PO tetap auditable & bisa dipulihkan.
    peran_asli = models.CharField(max_length=200, blank=True, default='')
    kebutuhan_asli = models.CharField(max_length=1000, blank=True, default='')
    alasan_asli = models.CharField(max_length=1000, blank=True, default='')
    pernah_disunting = models.BooleanField(default=False)
    disunting_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='user_story_disunting_set',
    )
    tanggal_disunting = models.DateTimeField(null=True, blank=True)

    skor_prioritas = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    kategori_prioritas = models.CharField(max_length=10, choices=LevelPrioritas.choices, default=LevelPrioritas.RENDAH)
    status_persetujuan = models.CharField(max_length=25, choices=StatusPersetujuan.choices, default=StatusPersetujuan.MENUNGGU_PERSETUJUAN)
    pengguna = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='user_story_disetujui_set')
    alasan_diabaikan = models.CharField(max_length=500, blank=True, default='')
    tanggal_disusun = models.DateTimeField(auto_now_add=True)
    tanggal_persetujuan = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'User Story'
        verbose_name_plural = 'User Story'
        ordering = ['-skor_prioritas']

    def __str__(self):
        return f"Sebagai {self.peran}, saya ingin {self.kebutuhan[:50]}..."

    @property
    def kalimat(self):
        return _format_kalimat(self.peran, self.kebutuhan, self.alasan)

    @property
    def kalimat_asli(self):
        if self.pernah_disunting or self.peran_asli or self.kebutuhan_asli:
            return _format_kalimat(
                self.peran_asli or self.peran,
                self.kebutuhan_asli or self.kebutuhan,
                self.alasan_asli,
            )
        return self.kalimat

    @property
    def sudah_disunting(self):
        """True bila teks aktif saat ini berbeda dari versi asli AI."""
        if not self.pernah_disunting:
            return False
        return (
            self.peran != self.peran_asli
            or self.kebutuhan != self.kebutuhan_asli
            or self.alasan != self.alasan_asli
        )


class RiwayatEditUserStory(models.Model):
    """Log append-only setiap suntingan dan pemulihan teks User Story (FR-APP-06)."""

    class Aksi(models.TextChoices):
        SUNTING = 'SUNTING', 'Disunting'
        PULIHKAN = 'PULIHKAN', 'Dipulihkan'

    user_story = models.ForeignKey(
        UserStory, on_delete=models.CASCADE, related_name='riwayat_edit_set',
    )
    versi = models.PositiveIntegerField()
    aksi = models.CharField(max_length=20, choices=Aksi.choices, default=Aksi.SUNTING)
    peran_sebelum = models.CharField(max_length=200)
    kebutuhan_sebelum = models.CharField(max_length=1000)
    alasan_sebelum = models.CharField(max_length=1000, blank=True, default='')
    peran_sesudah = models.CharField(max_length=200)
    kebutuhan_sesudah = models.CharField(max_length=1000)
    alasan_sesudah = models.CharField(max_length=1000, blank=True, default='')
    catatan = models.CharField(max_length=300, blank=True, default='')
    pengguna = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='riwayat_edit_user_story_set',
    )
    tanggal = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Riwayat Suntingan User Story'
        verbose_name_plural = 'Riwayat Suntingan User Story'
        ordering = ['-versi', '-tanggal']
        constraints = [
            models.UniqueConstraint(
                fields=['user_story', 'versi'],
                name='uniq_riwayat_edit_story_versi',
            ),
        ]

    def __str__(self):
        return f"UserStory #{self.user_story_id} v{self.versi} ({self.aksi})"

    @property
    def kalimat_sebelum(self):
        return _format_kalimat(self.peran_sebelum, self.kebutuhan_sebelum, self.alasan_sebelum)

    @property
    def kalimat_sesudah(self):
        return _format_kalimat(self.peran_sesudah, self.kebutuhan_sesudah, self.alasan_sesudah)
