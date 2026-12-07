from django.contrib import admin
from .models import RiwayatEditUserStory, UserStory


@admin.register(UserStory)
class UserStoryAdmin(admin.ModelAdmin):
    list_display = (
        'peran',
        'kebutuhan',
        'kategori_prioritas',
        'status_persetujuan',
        'skor_prioritas',
        'pernah_disunting',
    )
    list_filter = ('status_persetujuan', 'kategori_prioritas', 'pernah_disunting')


@admin.register(RiwayatEditUserStory)
class RiwayatEditUserStoryAdmin(admin.ModelAdmin):
    list_display = ('user_story', 'versi', 'aksi', 'pengguna', 'tanggal')
    list_filter = ('aksi',)
