from django.contrib import admin
from .models import Aplikasi, RiwayatScraping, Ulasan

@admin.register(Aplikasi)
class AplikasiAdmin(admin.ModelAdmin):
    list_display = ('nama_aplikasi', 'package_name', 'aktif')

@admin.register(Ulasan)
class UlasanAdmin(admin.ModelAdmin):
    list_display = ('aplikasi', 'skor_bintang', 'status_filter', 'alasan_filter', 'tanggal_ulasan')
    list_filter = ('status_filter', 'alasan_filter', 'aplikasi')

@admin.register(RiwayatScraping)
class RiwayatScrapingAdmin(admin.ModelAdmin):
    list_display = ('aplikasi', 'status', 'kebijakan', 'jumlah_baru', 'last_success_checkpoint', 'mulai_pada')
    list_filter = ('status', 'kebijakan', 'aplikasi')
