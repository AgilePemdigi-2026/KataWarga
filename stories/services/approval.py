"""
Layanan persetujuan dan validasi User Story oleh Product Owner.

Fitur #8: Persetujuan User Story
Fitur #9: Menyimpan User Story ke Backlog
"""

from django.db import transaction
from django.utils import timezone

from backlog.services.saver import save_to_backlog
from stories.models import UserStory


class ApprovalError(Exception):
    """Error saat persetujuan atau penyimpanan backlog gagal."""
    pass


def setujui_user_story(user_story, validator_user=None):
    """
    Menyetujui User Story dan menyimpannya ke backlog secara atomik.

    Alur:
    1. Kunci baris UserStory (select_for_update) agar tidak menimpa edit RE/PO paralel.
    2. Tolak bila status saat ini DIABAIKAN.
    3. Ubah status ke DISETUJUI dengan update_fields terbatas (teks WHO/WHAT/WHY aman).
    4. Simpan ke BacklogItem (idempoten untuk FR-SIM-03); rollback penuh jika gagal.
    """
    with transaction.atomic():
        locked = UserStory.objects.select_for_update().get(pk=user_story.pk)
        if locked.status_persetujuan == UserStory.StatusPersetujuan.DIABAIKAN:
            raise ApprovalError("User Story yang sudah diabaikan tidak dapat disetujui.")

        if locked.status_persetujuan != UserStory.StatusPersetujuan.DISETUJUI:
            locked.status_persetujuan = UserStory.StatusPersetujuan.DISETUJUI
            locked.tanggal_persetujuan = timezone.now()
            update_fields = ["status_persetujuan", "tanggal_persetujuan"]

            if validator_user and getattr(validator_user, "is_authenticated", False):
                locked.pengguna = validator_user
                update_fields.append("pengguna")

            locked.save(update_fields=update_fields)

        try:
            save_to_backlog(locked)
        except Exception as exc:
            raise ApprovalError(
                f"Gagal menyimpan User Story ke backlog: {exc}"
            ) from exc

    # Sinkronkan objek pemanggil agar tidak memegang state basi
    user_story.status_persetujuan = locked.status_persetujuan
    user_story.tanggal_persetujuan = locked.tanggal_persetujuan
    user_story.pengguna_id = locked.pengguna_id
    return locked


def abaikan_user_story(user_story, alasan=""):
    """
    Mengabaikan User Story secara atomik.

    Menolak pengabaian User Story yang sudah berstatus DISETUJUI agar tidak
    meninggalkan BacklogItem yatim di Sprint Backlog.
    """
    with transaction.atomic():
        locked = UserStory.objects.select_for_update().get(pk=user_story.pk)
        if locked.status_persetujuan == UserStory.StatusPersetujuan.DISETUJUI:
            raise ApprovalError(
                "User Story yang sudah disetujui ke backlog tidak dapat diabaikan."
            )

        locked.status_persetujuan = UserStory.StatusPersetujuan.DIABAIKAN
        locked.alasan_diabaikan = (alasan or "").strip()[:500]
        locked.save(update_fields=["status_persetujuan", "alasan_diabaikan"])

    user_story.status_persetujuan = locked.status_persetujuan
    user_story.alasan_diabaikan = locked.alasan_diabaikan
    return locked
